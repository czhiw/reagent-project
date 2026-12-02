"""远程安装包验收（DCOM/WMI 触发 + HTTP 传输，不依赖 SMB 共享）

为什么这样设计：
  目标机 192.168.7.89（Win11 专业版）的 SMB 共享从本机访问一律返回“找不到网络名”，
  但 DCOM/WMI 可用（对方已设 LocalAccountTokenFilterPolicy=1）。所以：

  1. 本机起临时 HTTP 服务（默认 192.168.7.156:8899），提供安装包与远程脚本；
  2. 用 WMI(DCOM) 在目标机上创建进程执行 remote-test-<runid>.ps1；
  3. 远程脚本每步 PASS/FAIL 通过 HTTP POST 回传，本机只接受本次 runid 的报告
     （避免上一轮残留进程串台）；
  4. 触发前先远程清理上一轮残留进程与 C:\\ReagentTestTemp。

用法：
  python build\\tools\\remote_http_test.py
      [--exe release\\Reagent-Setup-0.6.7-x64.exe] [--host 192.168.7.89]
      [--user admin] [--password hanxing1302]
      [--listen 192.168.7.156] [--port 8899] [--timeout 1200]
"""
import argparse
import http.server
import os
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SERVE_DIR = os.path.join(ROOT, 'build', 'tmp', 'remote-serve')
REPORT = os.path.join(ROOT, 'build', 'tmp', 'remote-report.log')
TEMPLATE = os.path.join(ROOT, 'build', 'tools', 'remote', 'remote-test.ps1')

RUNID = ''
report_lines = []
stale_lines = []
done = threading.Event()


def log(msg):
    print(msg, flush=True)
    with open(REPORT, 'a', encoding='utf-8') as fh:
        fh.write(msg + '\n')


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        name = os.path.basename(urllib.parse.urlparse(self.path).path)
        target = os.path.join(SERVE_DIR, name)
        if not os.path.isfile(target):
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header('Content-Type', 'application/octet-stream')
        self.send_header('Content-Length', str(os.path.getsize(target)))
        self.end_headers()
        with open(target, 'rb') as fh:
            while True:
                chunk = fh.read(1 << 20)
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except Exception:
                    return

    def do_POST(self):
        length = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(length).decode('utf-8', 'replace') if length else ''
        if urllib.parse.urlparse(self.path).path == '/report':
            for line in body.splitlines():
                if RUNID and not line.startswith(RUNID):
                    stale_lines.append(line)
                    print('[stale] ' + line[:100], flush=True)
                    continue
                print(line, flush=True)
                report_lines.append(line)
            with open(REPORT, 'a', encoding='utf-8') as fh:
                fh.write(body + '\n')
            if any(l.endswith('DONE') for l in body.splitlines()):
                done.set()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'ok')


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _q(v):
    return "'" + str(v).replace("'", "''") + "'"


def _run_ps(script_text, tag):
    script = os.path.join(ROOT, 'build', 'tmp', f'{tag}.ps1')
    with open(script, 'w', encoding='utf-8-sig') as fh:
        fh.write(script_text)
    r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', script],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    return r.returncode, (r.stdout or '').strip(), (r.stderr or '').strip()


def _session_prelude(host, user, password):
    return f'''$opt = New-CimSessionOption -Protocol Dcom
$cred = New-Object System.Management.Automation.PSCredential({_q(user)}, (ConvertTo-SecureString {_q(password)} -AsPlainText -Force))
$s = New-CimSession -ComputerName {_q(host)} -Credential $cred -SessionOption $opt
'''


def remote_cleanup(host, user, password):
    inner = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and "
             "($_.CommandLine -like '*remote-test*' -or $_.CommandLine -like '*setup-*.exe*') } | "
             "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; "
             "Start-Sleep -Seconds 2; "
             "Remove-Item C:\\\\ReagentTestTemp -Recurse -Force -ErrorAction SilentlyContinue")
    ps = _session_prelude(host, user, password) + f'''
$cmd = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "' + {_q(inner)} + '"'
Invoke-CimMethod -CimSession $s -ClassName Win32_Process -MethodName Create -Arguments @{{ CommandLine = $cmd }} | Out-Null
Remove-CimSession $s
'''
    rc, out, err = _run_ps(ps, 'cleanup-remote')
    log(f'[cleanup] exit={rc} {err[:200]}')
    time.sleep(8)


def trigger(host, user, password, script_url):
    cmd = ('powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "'
           'New-Item -ItemType Directory -Force -Path C:\\\\ReagentTestTemp | Out-Null; '
           f'iwr -UseBasicParsing {script_url} -OutFile C:\\\\ReagentTestTemp\\\\rt.ps1; '
           '& C:\\\\ReagentTestTemp\\\\rt.ps1"')
    ps = _session_prelude(host, user, password) + f'''
$r = Invoke-CimMethod -CimSession $s -ClassName Win32_Process -MethodName Create -Arguments @{{ CommandLine = {_q(cmd)} }}
$r.ProcessId
Remove-CimSession $s
'''
    rc, out, err = _run_ps(ps, 'trigger-remote')
    log(f'[trigger] exit={rc} pid={out} {err[:300]}')
    return rc == 0


def main():
    global RUNID
    ap = argparse.ArgumentParser()
    ap.add_argument('--exe', default=os.path.join('release', 'Reagent-Setup-0.6.7-x64.exe'))
    ap.add_argument('--host', default='192.168.7.89')
    ap.add_argument('--user', default='admin')
    ap.add_argument('--password', default='hanxing1302')
    ap.add_argument('--listen', default='192.168.7.156')
    ap.add_argument('--port', type=int, default=8899)
    ap.add_argument('--timeout', type=int, default=1200)
    args = ap.parse_args()

    exe = args.exe if os.path.isabs(args.exe) else os.path.join(ROOT, args.exe)
    if not os.path.isfile(exe):
        sys.exit(f'找不到安装包：{exe}')

    RUNID = time.strftime('%H%M%S')
    host_user = f'{args.host}\\{args.user}'

    # 准备服务目录
    os.makedirs(SERVE_DIR, exist_ok=True)
    for name in os.listdir(SERVE_DIR):
        try:
            os.remove(os.path.join(SERVE_DIR, name))
        except OSError:
            pass
    shutil.copy2(exe, os.path.join(SERVE_DIR, 'installer.exe'))

    base = f'http://{args.listen}:{args.port}'
    script_name = f'remote-test-{RUNID}.ps1'
    tpl = (open(TEMPLATE, encoding='utf-8').read()
           .replace('__BASE__', f'{args.listen}:{args.port}')
           .replace('__RUNID__', RUNID))
    with open(os.path.join(SERVE_DIR, script_name), 'w', encoding='utf-8-sig', newline='\r\n') as fh:
        fh.write(tpl)

    with open(REPORT, 'w', encoding='utf-8') as fh:
        fh.write(f'== {time.strftime("%Y-%m-%d %H:%M:%S")} 远程验收 runid={RUNID} '
                 f'host={args.host} exe={os.path.basename(exe)}\n')

    httpd = Server(('0.0.0.0', args.port), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    log(f'[http] 已启动 {base}  runid={RUNID}  安装包 {os.path.getsize(exe) / 1048576:.1f} MB')

    remote_cleanup(args.host, host_user, args.password)

    if not trigger(args.host, host_user, args.password, f'{base}/{script_name}'):
        log('[trigger] 远程触发失败：检查 DCOM/凭据/网络')
        httpd.shutdown()
        return 1

    deadline = time.time() + args.timeout
    last = time.time()
    while time.time() < deadline and not done.is_set():
        time.sleep(2)
        if time.time() - last > 90:
            last = time.time()
            log('[wait] 仍在等待远程回传 ...')

    httpd.shutdown()

    fails = [l for l in report_lines if ' FAIL ' in l or l.endswith(' FAIL') or '| FAIL' in l]
    passes = [l for l in report_lines if '| PASS' in l]
    log(f'== 结果：PASS {len(passes)} 项，FAIL {len(fails)} 项，过期(非本次) {len(stale_lines)} 行'
        + ('' if done.is_set() else '（未收到 DONE：超时/远程中断）'))
    return 0 if (done.is_set() and not fails) else 1


if __name__ == '__main__':
    sys.exit(main())
