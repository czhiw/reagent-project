import subprocess, os, time, shutil, json, urllib.request, ssl

EXE = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.5.2-x64.exe'
ROOT = r'C:\Users\admin\AppData\Local\Programs\Reagent'
DATA = r'D:\code\48reagent-for-window\build\tmp\d050'
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE

def ok(label, cond):
    print(('PASS ' if cond else 'FAIL ') + label)

shutil.rmtree(DATA, ignore_errors=True)
t = time.time()
r = subprocess.run([EXE, '/S'])
print('install', r.returncode, round(time.time() - t), 's')

cb = os.path.join(ROOT, 'codebuddy')
ok('codebuddy 源码存在', os.path.isfile(os.path.join(cb, 'web.py')))
ok('启动器 run.py', os.path.isfile(os.path.join(cb, 'run.py')))
ok('py311 运行时', os.path.isfile(os.path.join(ROOT, 'runtime', 'py311', 'python.exe')))
ok('py311 含 fastapi', os.path.isdir(os.path.join(ROOT, 'runtime', 'py311', 'Lib', 'site-packages', 'fastapi')))
ok('未带作者 .env', not os.path.isfile(os.path.join(cb, '.env')))
ok('未带作者凭据', not any(os.scandir(os.path.join(cb, '.codebuddy_creds'))), ) if os.path.isdir(os.path.join(cb, '.codebuddy_creds')) else ok('未带作者凭据', True)
ok('未带作者 config', not any(os.scandir(os.path.join(cb, 'config')))) if os.path.isdir(os.path.join(cb, 'config')) else ok('未带作者 config', True)
ok('未带 venv', not os.path.isdir(os.path.join(cb, 'venv')))
ok('未带 start.bat', not os.path.isfile(os.path.join(cb, 'start.bat')))

adm = open(os.path.join(cb, 'frontend', 'admin.html'), encoding='utf-8', errors='replace').read()
ok('面板去品牌化', 'CodeBuddy' not in adm)
ok('面板有积分用量', 'data-reagent-usage-page' in adm)
ok('面板有默认密码提示', 'data-reagent-default-password' in adm)

gate = open(os.path.join(ROOT, 'app', 'dist', 'client', 'index.html'), encoding='utf-8').read()
ok('门页有防闪现遮罩', 'id="bootMask"' in gate and 'body.ready .gate' in gate and 'function reveal()' in gate)
ok('默认模型文案已更新', 'deepseek-v4-flash' in gate and '模型名称 <b>auto</b>' not in gate)

ob = open(os.path.join(ROOT, 'bin', 'onboard.mjs'), encoding='utf-8').read()
ok('onboard 用 python 启动', "spawn(python, [runner]" in ob)
ok('onboard 默认模型 deepseek-v4-flash', "MODEL_NAME = 'deepseek-v4-flash'" in ob)
ok('onboard 开启多模态', "support: ['text', 'image']" in ob)

# 启动服务（onboard 会拉起 1.6.1）
env = dict(os.environ, WEB_PORT='8782', REAGENT_WEB_DATA_DIR=DATA)
outf = open(r'D:\code\48reagent-for-window\build\tmp\rl7.log', 'wb')
subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-start.cmd')], env=env, stdout=outf, stderr=subprocess.STDOUT, timeout=500)
outf.close()

health = None
for _ in range(40):
    time.sleep(2)
    try:
        with urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=3) as r2:
            health = json.loads(r2.read()); break
    except Exception:
        pass
print('  /health:', {k: health.get(k) for k in ('status', 'version', 'password_configured')} if health else 'FAILED')
ok('模型服务 1.6.1 已启动', bool(health) and health.get('version') == '1.6.1')
ok('密码已配置', bool(health) and health.get('password_configured') is True)

if health:
    req = urllib.request.Request('http://127.0.0.1:8001/codebuddy/v1/models', headers={'Authorization': 'Bearer admin123'})
    with urllib.request.urlopen(req, timeout=10) as r3:
        models = json.loads(r3.read()).get('data', [])
    ids = [m['id'] for m in models]
    print('  模型数:', len(ids), '| 含 deepseek-v4-flash:', 'deepseek-v4-flash' in ids)
    ok('模型列表 22 个', len(ids) == 22)
    ok('含默认模型 deepseek-v4-flash', 'deepseek-v4-flash' in ids)

envtxt = open(os.path.join(cb, '.env'), encoding='utf-8', errors='replace').read()
ok('.env 密码 admin123', 'CODEBUDDY_PASSWORD=admin123' in envtxt)
ok('.env 监听 127.0.0.1', 'CODEBUDDY_HOST=127.0.0.1' in envtxt)

# 停止
subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
time.sleep(2)
subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'codebuddy-stop.cmd')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
time.sleep(2)
try:
    urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=2)
    alive = True
except Exception:
    alive = False
ok('codebuddy-stop 能停掉 python 服务', not alive)

subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'])
t = time.time()
while time.time() - t < 300 and os.path.exists(ROOT):
    time.sleep(2)
ok('卸载完成', not os.path.exists(ROOT))
shutil.rmtree(DATA, ignore_errors=True)
