#!/usr/bin/env python3
"""
ReAgent 公网网关控制面（零依赖，Python 3 stdlib）

职责：
  1. 按「机器码」给每台 ReAgent 分配一个公网端口 + 一个本地后端端口 + 一个 tunnel token
  2. 生成 frpc 侧所需的连接参数（host/port/token/remotePort）
  3. 按分配结果生成 Nginx 反向代理配置（每个用户一个 listen 端口），并 reload
  4. 心跳 / 状态 / 停用

端口规划（可改）：
  frps 接入端口   7000                  （frpc -> 网关）
  后端端口段      30000-30099           （frps 分配给 frpc，仅监听 127.0.0.1）
  公网端口段      20000-20099           （Nginx 对外，TLS 由网关证书终止）

对外 API（默认只监听 127.0.0.1:8099，通过 Nginx 或 SSH 隧道访问）：
  POST /api/tunnel/register   {"machineCode": "...", "version": "0.10.0"}
  POST /api/tunnel/heartbeat  {"machineCode": "...", "token": "..."}
  GET  /api/tunnel/status?machineCode=...
  GET  /api/tunnel/config?machineCode=...&token=...     （给 frpc 拉配置）
  GET  /api/admin/users?key=ADMIN_KEY
  POST /api/admin/disable     {"key": "...", "machineCode": "...", "enabled": false}
  GET  /healthz
"""
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE = "/opt/rgtg"
DB_PATH = os.path.join(BASE, "data", "gateway.db")
ADMIN_KEY_PATH = os.path.join(BASE, "data", "admin.key")
FRPS_TOKEN_PATH = os.path.join(BASE, "data", "frps.token")
NGINX_DIR = "/etc/nginx/conf.d/rgtg-users"
OFFLINE_PAGE_DIR = os.environ.get("RGTG_OFFLINE_PAGE_DIR", "/opt/rgtg/www")
OFFLINE_PAGE_NAME = "offline.html"
# 优先用 Let's Encrypt 正式证书（域名可信，浏览器/App 不再报错）；没有就回退自签
LE_DIR = os.environ.get("RGTG_LE_DIR", "/etc/letsencrypt/live/reagent.ominibits.cn")
CERT = os.path.join(LE_DIR, "fullchain.pem") if os.path.exists(os.path.join(LE_DIR, "fullchain.pem")) else os.path.join(BASE, "conf", "gw.crt")
KEY = os.path.join(LE_DIR, "privkey.pem") if os.path.exists(os.path.join(LE_DIR, "privkey.pem")) else os.path.join(BASE, "conf", "gw.key")

PUBLIC_HOST = os.environ.get("RGTG_PUBLIC_HOST", "39.107.204.56")
PUBLIC_PORT_START = int(os.environ.get("RGTG_PUBLIC_PORT_START", "20000"))
PUBLIC_PORT_END = int(os.environ.get("RGTG_PUBLIC_PORT_END", "20099"))
BACKEND_PORT_START = int(os.environ.get("RGTG_BACKEND_PORT_START", "30000"))
BACKEND_PORT_END = int(os.environ.get("RGTG_BACKEND_PORT_END", "30099"))
FRPS_PORT = int(os.environ.get("RGTG_FRPS_PORT", "7000"))
# 每个用户一个子域名：u<公网端口>.<PUBLIC_HOST>，统一走 443
PUBLIC_SCHEME = os.environ.get("RGTG_PUBLIC_SCHEME", "https")
SUBDOMAIN_PREFIX = os.environ.get("RGTG_SUBDOMAIN_PREFIX", "u")
# 过渡期：同时保留旧的「域名:200xx / IP:200xx」端口访问
LEGACY_PORTS = os.environ.get("RGTG_LEGACY_PORTS", "1") not in ("0", "false", "no")
API_PORT = int(os.environ.get("RGTG_API_PORT", "8099"))
API_BIND = os.environ.get("RGTG_API_BIND", "0.0.0.0")   # 客户端要能访问；建议在安全组里限定来源
ENROLL_SECRET_PATH = os.path.join(BASE, "data", "enroll.secret")

MACHINE_CODE_RE = re.compile(r"^[0-9a-f]{128}$", re.I)
LOCK = threading.Lock()


def read_or_create(path, value_factory):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(value_factory())
        os.chmod(path, 0o600)
    with open(path, encoding="utf-8") as fh:
        return fh.read().strip()


ADMIN_KEY = read_or_create(ADMIN_KEY_PATH, lambda: secrets.token_urlsafe(24))
# 可选：注册时校验共享口令（存在该文件就校验），挡住随手扫描
ENROLL_SECRET = ""
if os.path.exists(ENROLL_SECRET_PATH):
    with open(ENROLL_SECRET_PATH, encoding="utf-8") as fh:
        ENROLL_SECRET = fh.read().strip()
FRPS_TOKEN = read_or_create(FRPS_TOKEN_PATH, lambda: secrets.token_urlsafe(32))


def db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS tunnels (
               machine_code TEXT PRIMARY KEY,
               public_port  INTEGER NOT NULL UNIQUE,
               backend_port INTEGER NOT NULL UNIQUE,
               token        TEXT NOT NULL,
               enabled      INTEGER NOT NULL DEFAULT 1,
               version      TEXT,
               note         TEXT,
               created_at   TEXT NOT NULL,
               last_seen    TEXT,
               remote_ip    TEXT
           )"""
    )
    conn.commit()
    return conn


def short_code(machine_code):
    return machine_code[:12].lower()


def subdomain(machine_code, public_port):
    return f"{SUBDOMAIN_PREFIX}{public_port}.{PUBLIC_HOST}"


def _proxy_block(backend_port, indent="    "):
    return f"""{indent}client_max_body_size 1024m;
{indent}proxy_request_buffering off;
{indent}proxy_buffering off;
{indent}proxy_http_version 1.1;
{indent}proxy_read_timeout 3600s;
{indent}proxy_send_timeout 3600s;
{indent}proxy_set_header Host 127.0.0.1:{backend_port};
{indent}proxy_set_header X-Real-IP $remote_addr;
{indent}proxy_set_header X-Forwarded-For $remote_addr;
{indent}proxy_set_header X-Forwarded-Proto $scheme;
{indent}proxy_set_header Upgrade $http_upgrade;
{indent}proxy_set_header Connection $connection_upgrade;
{indent}proxy_ssl_server_name on;
{indent}proxy_ssl_verify off;
"""


def nginx_conf(machine_code, public_port, backend_port):
    """每个用户一个配置：子域名 443 分发（主），可选保留旧端口访问（过渡）"""
    host = subdomain(machine_code, public_port)
    parts = [
        f"# machine: {short_code(machine_code)}  (auto-generated, do not edit)",
        "server {",
        "    listen 443 ssl;",
        "    listen [::]:443 ssl;",
        f"    server_name {host};",
        "",
        f"    ssl_certificate     {CERT};",
        f"    ssl_certificate_key {KEY};",
        "    ssl_protocols TLSv1.2 TLSv1.3;",
        "",
        _proxy_block(backend_port),
        "    proxy_intercept_errors on;",
        "    error_page 502 503 504 /__offline.html;",
        f"    location = /__offline.html {{ internal; root {OFFLINE_PAGE_DIR}; }}",
        f"    location / {{ proxy_pass https://127.0.0.1:{backend_port}; }}",
        "}",
    ]
    if LEGACY_PORTS:
        parts += [
            "",
            "server {",
            f"    listen {public_port} ssl;",
            f"    listen [::]:{public_port} ssl;",
            "    server_name _;",
            "",
            f"    ssl_certificate     {CERT};",
            f"    ssl_certificate_key {KEY};",
            "    ssl_protocols TLSv1.2 TLSv1.3;",
            "",
            _proxy_block(backend_port),
            "    proxy_intercept_errors on;",
            "    error_page 502 503 504 /__offline.html;",
            f"    location = /__offline.html {{ internal; root {OFFLINE_PAGE_DIR}; }}",
            f"    location / {{ proxy_pass https://127.0.0.1:{backend_port}; }}",
            "}",
        ]
    return "\n".join(parts) + "\n"


def write_user_conf(machine_code, public_port, backend_port):
    os.makedirs(NGINX_DIR, exist_ok=True)
    path = os.path.join(NGINX_DIR, f"{short_code(machine_code)}.conf")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(nginx_conf(machine_code, public_port, backend_port))
    return path


def remove_user_conf(machine_code):
    path = os.path.join(NGINX_DIR, f"{short_code(machine_code)}.conf")
    if os.path.exists(path):
        os.unlink(path)


def reload_nginx():
    test = subprocess.run(["nginx", "-t"], capture_output=True, text=True)
    if test.returncode != 0:
        return False, (test.stderr or test.stdout).strip()[:500]
    reload_proc = subprocess.run(["systemctl", "reload", "nginx"], capture_output=True, text=True)
    if reload_proc.returncode != 0:
        subprocess.run(["nginx", "-s", "reload"], capture_output=True, text=True)
    return True, "ok"


def allocate(conn, machine_code, version=None, remote_ip=None):
    row = conn.execute("SELECT * FROM tunnels WHERE machine_code = ?", (machine_code,)).fetchone()
    if row:
        conn.execute(
            "UPDATE tunnels SET last_seen = ?, remote_ip = COALESCE(?, remote_ip), version = COALESCE(?, version) WHERE machine_code = ?",
            (now(), remote_ip, version, machine_code),
        )
        conn.commit()
        return dict(row)

    used_public = {r[0] for r in conn.execute("SELECT public_port FROM tunnels")}
    used_backend = {r[0] for r in conn.execute("SELECT backend_port FROM tunnels")}
    public_port = next((p for p in range(PUBLIC_PORT_START, PUBLIC_PORT_END + 1) if p not in used_public), None)
    backend_port = next((p for p in range(BACKEND_PORT_START, BACKEND_PORT_END + 1) if p not in used_backend), None)
    if public_port is None or backend_port is None:
        raise RuntimeError("端口耗尽：请扩大 RGTG_PUBLIC_PORT_END / RGTG_BACKEND_PORT_END")

    token = secrets.token_urlsafe(24)
    conn.execute(
        """INSERT INTO tunnels (machine_code, public_port, backend_port, token, enabled, version, created_at, last_seen, remote_ip)
           VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)""",
        (machine_code, public_port, backend_port, token, version, now(), now(), remote_ip),
    )
    conn.commit()
    write_user_conf(machine_code, public_port, backend_port)
    reload_nginx()
    return dict(conn.execute("SELECT * FROM tunnels WHERE machine_code = ?", (machine_code,)).fetchone())


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def public_view(row):
    return {
        "machineCode": row["machine_code"],
        "host": PUBLIC_HOST,
        "port": row["public_port"],
        "url": f"{PUBLIC_SCHEME}://{subdomain(row['machine_code'], row['public_port'])}/",
        "backendPort": row["backend_port"],
        "token": row["token"],
        "enabled": bool(row["enabled"]),
        "frpsHost": PUBLIC_HOST,
        "frpsPort": FRPS_PORT,
        "frpsToken": FRPS_TOKEN,
        "proxyName": short_code(row["machine_code"]),
        "lastSeen": row["last_seen"],
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "rgtg/1.0"

    def log_message(self, fmt, *args):  # 静音默认访问日志
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 64 * 1024:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return {}

    def _client_ip(self):
        forwarded = self.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return self.client_address[0]

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if parsed.path == "/healthz":
            return self._send(200, {"ok": True, "time": now()})

        if parsed.path == "/api/tunnel/status":
            code = (query.get("machineCode") or [""])[0].lower()
            if not MACHINE_CODE_RE.match(code):
                return self._send(400, {"error": "machineCode 不合法"})
            with LOCK:
                conn = db()
                row = conn.execute("SELECT * FROM tunnels WHERE machine_code = ?", (code,)).fetchone()
                conn.close()
            if not row:
                return self._send(404, {"error": "尚未注册"})
            data = public_view(row)
            data.pop("frpsToken", None)
            return self._send(200, data)

        if parsed.path == "/api/tunnel/config":
            code = (query.get("machineCode") or [""])[0].lower()
            token = (query.get("token") or [""])[0]
            with LOCK:
                conn = db()
                row = conn.execute("SELECT * FROM tunnels WHERE machine_code = ?", (code,)).fetchone()
                conn.close()
            if not row or row["token"] != token:
                return self._send(403, {"error": "token 无效"})
            if not row["enabled"]:
                return self._send(403, {"error": "该机器已被停用"})
            return self._send(200, public_view(row))

        if parsed.path == "/api/admin/users":
            if (query.get("key") or [""])[0] != ADMIN_KEY:
                return self._send(403, {"error": "forbidden"})
            conn = db()
            rows = [public_view(r) for r in conn.execute("SELECT * FROM tunnels ORDER BY public_port")]
            conn.close()
            for item in rows:
                item.pop("frpsToken", None)
                item.pop("token", None)
            return self._send(200, {"count": len(rows), "users": rows})

        return self._send(404, {"error": "not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        body = self._body()
        ip = self._client_ip()

        if parsed.path == "/api/tunnel/register":
            code = str(body.get("machineCode") or "").strip().lower()
            if ENROLL_SECRET and str(body.get("enroll") or "") != ENROLL_SECRET:
                return self._send(403, {"error": "enroll 口令无效"})
            if not MACHINE_CODE_RE.match(code):
                return self._send(400, {"error": "machineCode 必须是 128 位十六进制"})
            version = str(body.get("version") or "")[:40]
            with LOCK:
                conn = db()
                try:
                    row = allocate(conn, code, version, ip)
                except Exception as exc:  # noqa: BLE001
                    conn.close()
                    return self._send(500, {"error": str(exc)})
                conn.close()
            if not row["enabled"]:
                return self._send(403, {"error": "该机器已被停用，请联系管理员"})
            return self._send(200, public_view(row))

        if parsed.path == "/api/tunnel/heartbeat":
            code = str(body.get("machineCode") or "").strip().lower()
            token = str(body.get("token") or "")
            with LOCK:
                conn = db()
                row = conn.execute("SELECT * FROM tunnels WHERE machine_code = ?", (code,)).fetchone()
                if not row or row["token"] != token:
                    conn.close()
                    return self._send(403, {"error": "token 无效"})
                conn.execute("UPDATE tunnels SET last_seen = ?, remote_ip = ? WHERE machine_code = ?", (now(), ip, code))
                conn.commit()
                conn.close()
            return self._send(200, {"ok": True, "time": now()})

        if parsed.path == "/api/admin/disable":
            if str(body.get("key") or "") != ADMIN_KEY:
                return self._send(403, {"error": "forbidden"})
            code = str(body.get("machineCode") or "").strip().lower()
            enabled = 1 if body.get("enabled", True) else 0
            with LOCK:
                conn = db()
                row = conn.execute("SELECT * FROM tunnels WHERE machine_code = ?", (code,)).fetchone()
                if not row:
                    conn.close()
                    return self._send(404, {"error": "未找到"})
                conn.execute("UPDATE tunnels SET enabled = ? WHERE machine_code = ?", (enabled, code))
                conn.commit()
                conn.close()
                if enabled:
                    write_user_conf(code, row["public_port"], row["backend_port"])
                else:
                    remove_user_conf(code)
                reload_nginx()
            return self._send(200, {"ok": True, "enabled": bool(enabled)})

        return self._send(404, {"error": "not found"})


def bootstrap():
    conn = db()
    rows = conn.execute("SELECT * FROM tunnels WHERE enabled = 1").fetchall()
    conn.close()
    os.makedirs(NGINX_DIR, exist_ok=True)
    for row in rows:
        write_user_conf(row["machine_code"], row["public_port"], row["backend_port"])
    ok, message = reload_nginx()
    print(f"[bootstrap] {len(rows)} users, nginx reload: {ok} {message}", flush=True)


if __name__ == "__main__":
    bootstrap()
    server = ThreadingHTTPServer((API_BIND, API_PORT), Handler)
    print(f"[control] listening on {API_BIND}:{API_PORT} public {PUBLIC_HOST}:{PUBLIC_PORT_START}-{PUBLIC_PORT_END}", flush=True)
    server.serve_forever()
