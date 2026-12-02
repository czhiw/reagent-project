import subprocess, os, time, ssl, urllib.request, shutil, json

EXE = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.2.0-x64.exe'
ROOT = r'C:\Users\admin\AppData\Local\Programs\Reagent'
DATA = r'C:\Users\admin\AppData\Local\Reagent'
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE

def run(*a, **kw):
    return subprocess.run(a, capture_output=True, text=True, encoding='utf-8', errors='replace', **kw)

def ok(label, cond):
    print(('PASS ' if cond else 'FAIL ') + label)
    return cond

def wait_gone(path, seconds=240):
    t = time.time()
    while time.time() - t < seconds:
        if not os.path.exists(path):
            return time.time() - t
        time.sleep(2)
    return None

shutil.rmtree(DATA, ignore_errors=True)
print('install ...')
t = time.time()
r = run(EXE, '/S')
print(f'  exit={r.returncode} {time.time()-t:.0f}s')

ok('install dir', os.path.isdir(ROOT))
ok('codebuddy 已内置', os.path.isfile(os.path.join(ROOT, 'codebuddy', 'CodeBuddy2API.exe')))
ok('codebuddy frontend', os.path.isdir(os.path.join(ROOT, 'codebuddy', '_internal')))
ok('onboard.mjs', os.path.isfile(os.path.join(ROOT, 'bin', 'onboard.mjs')))
ok('gate 页面已生成', os.path.isfile(os.path.join(ROOT, 'app', 'dist', 'client', 'app-original.html')))
src = open(os.path.join(ROOT, 'app', 'dist', 'client', 'index.html'), encoding='utf-8').read()
ok('gate 页面含机器码/联系电话', '13247633232' in src and 'machineCode' in src)
srv = open(os.path.join(ROOT, 'app', 'dist', 'server', 'index.js'), encoding='utf-8').read()
ok('服务端含授权网关接口', '/license/gate/install' in srv)
ok('上传上限补丁 1024MB', 'yt={singleFileUploadMb:1024}' in srv)
ok('企业名称默认值已清空', 'Kc=""' in srv)

# 文件版本信息：公司名称应为空
ps = subprocess.run(['powershell', '-NoProfile', '-Command',
    "(Get-Item '%s').VersionInfo | ConvertTo-Json -Compress" % EXE],
    capture_output=True, text=True, encoding='utf-8', errors='replace')
try:
    vi = json.loads(ps.stdout)
    print('  version info:', {k: vi.get(k) for k in ('FileVersion', 'ProductName', 'CompanyName')})
    ok('安装包公司名称为空', not (vi.get('CompanyName') or '').strip())
except Exception as e:
    print('  (无法读取版本信息)', e)

# 启动服务（走正式脚本）
env = dict(os.environ, WEB_PORT='8788')
r = run('cmd', '/c', os.path.join(ROOT, 'bin', 'server-start.cmd'), env=env)
time.sleep(3)
healthy = False
try:
    with urllib.request.urlopen('https://127.0.0.1:8788/api/healthz', context=ctx, timeout=5) as resp:
        healthy = resp.status == 200
except Exception as e:
    print('  health error:', e)
ok('服务启动（8788）', healthy)

# 授权网关接口（未授权状态）
try:
    with urllib.request.urlopen('https://127.0.0.1:8788/api/settings/system/license/gate', context=ctx, timeout=10) as resp:
        gate = json.loads(resp.read())
    print('  gate:', {k: (str(gate.get(k))[:40]) for k in ('status', 'onboarded')})
    ok('网关返回未授权 + 机器码', gate.get('status') in ('missing', 'invalid') and len(gate.get('machineCode') or '') == 128)
except Exception as e:
    ok('网关接口可用', False)
    print('  ', e)

# 公司名称/上传大小落库
try:
    import urllib.request as u2
    def post(path, data):
        rq = u2.Request('https://127.0.0.1:8788' + path, data=json.dumps(data).encode(), headers={'Content-Type': 'application/json'})
        return u2.urlopen(rq, context=ctx, timeout=10)
    post('/api/auth/bootstrap', {'username': 'admin', 'password': 'Admin@12345'})
    resp = post('/api/auth/login', {'username': 'admin', 'password': 'Admin@12345'})
    cookie = resp.headers.get('Set-Cookie', '').split(';')[0]
    rq = u2.Request('https://127.0.0.1:8788/api/settings/system/config', headers={'Cookie': cookie})
    cfg = json.loads(u2.urlopen(rq, context=ctx, timeout=10).read())['settings']
    print('  company:', cfg['company'], '| upload MB:', cfg['resource']['singleFileUploadMb'])
    ok('企业名称为空', cfg['company']['name'] == '')
    ok('默认上传上限 1024MB', cfg['resource']['singleFileUploadMb'] == 1024)
except Exception as e:
    ok('读取系统配置', False); print('  ', e)

# 停服务
run('cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd'), env=env)
time.sleep(3)

# 卸载
print('uninstall ...')
run(os.path.join(ROOT, 'Uninstall.exe'), '/S')
gone = wait_gone(ROOT)
ok(f'卸载完成（{gone if gone else ">timeout"}s）', gone is not None)
ok('codebuddy 已删除', not os.path.exists(os.path.join(ROOT, 'codebuddy')))
cb = subprocess.run(['tasklist'], capture_output=True, text=True, encoding='utf-8', errors='replace')
ok('CodeBuddy2API 进程已退出', 'CodeBuddy2API' not in cb.stdout)
