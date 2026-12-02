#!/usr/bin/env bash
# ReAgent 公网网关一键部署（Ubuntu 22.04/24.04）
# 用法： bash deploy-gateway.sh <公网IP>
set -euo pipefail

PUBLIC_HOST="${1:-39.107.204.56}"
BASE=/opt/rgtg
FRP_VER="${FRP_VER:-0.72.0}"

echo "==> 1/7 安装依赖（nginx / openssl / curl）"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq nginx openssl curl ca-certificates >/dev/null

echo "==> 2/7 下载 frp v${FRP_VER}"
mkdir -p "$BASE"/{bin,conf,data} /etc/nginx/conf.d/rgtg-users
if [ ! -x "$BASE/bin/frps" ]; then
  cd /tmp
  curl -fsSL -o frp.tar.gz "https://github.com/fatedier/frp/releases/download/v${FRP_VER}/frp_${FRP_VER}_linux_amd64.tar.gz"
  tar -xzf frp.tar.gz
  install -m 0755 "frp_${FRP_VER}_linux_amd64/frps" "$BASE/bin/frps"
  # Windows 端 frpc.exe 也一起下载，供安装包内置
  curl -fsSL -o frp-win.zip "https://github.com/fatedier/frp/releases/download/v${FRP_VER}/frp_${FRP_VER}_windows_amd64.zip"
  mkdir -p "$BASE/dist"
  cp frp-win.zip "$BASE/dist/frp_windows_amd64.zip"
  unzip -o -q frp-win.zip -d "$BASE/dist" || true
  rm -rf frp.tar.gz frp-win.zip "frp_${FRP_VER}_linux_amd64"
fi

echo "==> 3/7 生成网关自签证书（含 IP SAN：${PUBLIC_HOST}）"
if [ ! -f "$BASE/conf/gw.crt" ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
    -keyout "$BASE/conf/gw.key" -out "$BASE/conf/gw.crt" \
    -subj "/CN=ReAgent Gateway/O=ReAgent" \
    -addext "subjectAltName=IP:${PUBLIC_HOST},IP:127.0.0.1" >/dev/null 2>&1
  chmod 600 "$BASE/conf/gw.key"
fi

echo "==> 4/7 写 frps 配置"
FRPS_TOKEN_FILE="$BASE/data/frps.token"
if [ ! -f "$FRPS_TOKEN_FILE" ]; then head -c 32 /dev/urandom | base64 | tr -d '\n=+/' > "$FRPS_TOKEN_FILE"; chmod 600 "$FRPS_TOKEN_FILE"; fi
cat > "$BASE/conf/frps.toml" <<EOF
bindAddr = "0.0.0.0"
bindPort = 7000

# 只允许把后端端口映射到 30000-30099（仅 127.0.0.1 可达，由 Nginx 反代）
allowPorts = [{ start = 30000, end = 30099 }]

auth.method = "token"
auth.token = "$(cat "$FRPS_TOKEN_FILE")"

transport.tls.force = true

log.to = "$BASE/data/frps.log"
log.level = "info"
log.maxDays = 7
EOF

echo "==> 5/7 安装 systemd 服务"
cat > /etc/systemd/system/rgtg-frps.service <<EOF
[Unit]
Description=ReAgent Gateway frps
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=$BASE/bin/frps -c $BASE/conf/frps.toml
Restart=always
RestartSec=3
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/rgtg-control.service <<EOF
[Unit]
Description=ReAgent Gateway control plane
After=network-online.target nginx.service
Wants=network-online.target

[Service]
Type=simple
Environment=RGTG_PUBLIC_HOST=${PUBLIC_HOST}
WorkingDirectory=$BASE
ExecStart=/usr/bin/python3 $BASE/control.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

echo "==> 6/7 nginx 主配置补充（connection_upgrade 变量）"
if ! grep -q "map \$http_upgrade \$connection_upgrade" /etc/nginx/nginx.conf; then
  python3 - <<'PY'
path = '/etc/nginx/nginx.conf'
src = open(path, encoding='utf-8').read()
snippet = 'map $http_upgrade $connection_upgrade {\n    default upgrade;\n    \'\'      close;\n}\n'
if 'map $http_upgrade $connection_upgrade' not in src:
    idx = src.find('http {')
    assert idx >= 0
    src = src[:idx + len('http {')] + '\n' + snippet + src[idx + len('http {'):]
    open(path, 'w', encoding='utf-8').write(src)
    print('nginx.conf patched')
PY
fi
# 默认站点关掉（避免 80 端口冲突/无意义）
rm -f /etc/nginx/sites-enabled/default

echo "==> 7/7 启动服务"
systemctl daemon-reload
systemctl enable --now rgtg-frps >/dev/null
cp "$(dirname "$0")/control.py" "$BASE/control.py"
systemctl enable --now rgtg-control >/dev/null
systemctl restart nginx
sleep 2

echo
echo "==== 部署完成 ===="
echo "frps      : 0.0.0.0:7000 (token: $(cat "$BASE/data/frps.token"))"
echo "control   : 127.0.0.1:8099  admin key: $(cat "$BASE/data/admin.key")"
echo "public    : https://${PUBLIC_HOST}:20000-20099"
echo
echo "需要放行的安全组端口："
echo "  7000            (frpc 接入)"
echo "  20000-20099/tcp (用户公网访问)"
echo
echo "自检："
systemctl --no-pager --lines=0 status rgtg-frps rgtg-control | head -20
ss -lntp | grep -E ':(7000|8099)' || true
