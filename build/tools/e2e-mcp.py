import os, shutil, subprocess, time, ssl, urllib.request, json

EXE = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.2.3-x64.exe'
ROOT = r'C:\Users\admin\AppData\Local\Programs\Reagent'
TMP = r'D:\code\48reagent-for-window\build\tmp'
HOME = os.path.join(TMP, 'poisonedhome')
DATA = os.path.join(TMP, 'poisoneddata')
ctx = ssl.create_default_context(); ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE

def ok(label, cond):
    print(('PASS ' if cond else 'FAIL ') + label)

def runq(args, env=None, timeout=400):
    out = os.path.join(TMP, 'run-out.log')
    with open(out, 'wb') as fh:
        p = subprocess.run(args, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout, env=env)
    return p.returncode, open(out, 'rb').read().decode('gbk', 'replace')

shutil.rmtree(DATA, ignore_errors=True)
print('install ...')
t = time.time(); r = subprocess.run([EXE, '/S']); print('  exit', r.returncode, round(time.time()-t), 's')
ok('安装目录', os.path.isdir(ROOT))

# --- 复刻用户现场：mcp.json 里带 enabled 字段 + 顶层未知字段 + 一个 enabled:false 的服务 ---
os.makedirs(os.path.join(HOME, '.agents', 'mcp'), exist_ok=True)
poison = {
    "version": 1,                       # 顶层未知字段
    "mcpServers": {
        "playwright": {
            "description": "浏览器自动化",
            "command": "npx",
            "args": ["@playwright/mcp@latest", "--headless"],
            "timeout": 120000,
            "enabled": True             # 工作台原本不认识的字段
        },
        "disabled-one": {
            "command": "npx",
            "args": ["whatever"],
            "enabled": False
        }
    }
}
with open(os.path.join(HOME, '.agents', 'mcp', 'mcp.json'), 'w', encoding='utf-8') as fh:
    json.dump(poison, fh, ensure_ascii=False, indent=2)
print('  已写入带 enabled 字段的 mcp.json')

env = dict(os.environ, WEB_PORT='8798', USERPROFILE=HOME, HOME=HOME, REAGENT_WEB_DATA_DIR=DATA)
code, out = runq(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-start.cmd')], env=env)
print('  server-start exit', code)
tail = [l for l in out.splitlines() if 'MCP' in l or 'failed' in l or 'Error' in l]
for l in tail[:5]:
    print('   ', l)
try:
    with urllib.request.urlopen('https://127.0.0.1:8798/api/healthz', context=ctx, timeout=6) as resp:
        healthy = resp.status == 200
except Exception as e:
    healthy = False
    print('  health error:', e)
ok('带 enabled 字段时服务仍能启动', healthy)

if healthy:
    def req(path, data=None, cookie=None):
        h = {}; body = None
        if data is not None:
            body = json.dumps(data).encode(); h['Content-Type'] = 'application/json'
        if cookie: h['Cookie'] = cookie
        r = urllib.request.Request('https://127.0.0.1:8798' + path, data=body, headers=h)
        try:
            with urllib.request.urlopen(r, context=ctx, timeout=20) as resp:
                return resp.status, resp.headers, resp.read().decode('utf8', 'replace')
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read().decode('utf8', 'replace')
    req('/api/auth/bootstrap', {'username': 'admin', 'password': 'Admin@12345'})
    s, h, b = req('/api/auth/login', {'username': 'admin', 'password': 'Admin@12345'})
    cookie = h.get('Set-Cookie', '').split(';')[0]
    s, h, b = req('/api/settings/agent/mcp', cookie=cookie)
    servers = []
    if s == 200:
        data = json.loads(b)
        servers = data.get('servers') or data.get('mcpServers') or []
        names = [x.get('name') if isinstance(x, dict) else x for x in servers]
    else:
        names = []
    print('  MCP 列表:', names)
    ok('保留启用的 playwright', 'playwright' in names)
    ok('跳过 enabled:false 的服务', 'disabled-one' not in names)

runq(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd')], env=env)
time.sleep(2)
subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'])
t = time.time()
while time.time() - t < 300 and os.path.exists(ROOT):
    time.sleep(2)
ok('卸载完成', not os.path.exists(ROOT))
shutil.rmtree(DATA, ignore_errors=True)
shutil.rmtree(HOME, ignore_errors=True)
