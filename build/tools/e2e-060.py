import base64, json, os, shutil, ssl, subprocess, time, urllib.request

EXE = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.6.1-x64.exe'
ROOT = r'C:\Users\admin\AppData\Local\Programs\Reagent'
DATA = r'D:\code\48reagent-for-window\build\tmp\d060'
HOME = r'D:\code\48reagent-for-window\build\tmp\h060'
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE

def ok(l, c): print(('PASS ' if c else 'FAIL ') + l)

shutil.rmtree(DATA, ignore_errors=True)
shutil.rmtree(HOME, ignore_errors=True)
os.makedirs(HOME)

t = time.time()
r = subprocess.run([EXE, '/S'])
print('install', r.returncode, round(time.time() - t), 's')

ok('新版本 app 已打包', os.path.isfile(os.path.join(ROOT, 'app', 'migrations', 'user-storage.mjs')))
ok('detect-browser.mjs', os.path.isfile(os.path.join(ROOT, 'bin', 'detect-browser.mjs')))
srv = open(os.path.join(ROOT, 'app', 'dist', 'server', 'index.js'), encoding='utf-8', errors='replace').read()
ok('服务端支持 REAGENT_BROWSER', 'process.env.REAGENT_BROWSER' in srv)
ok('授权网关已注入', '/license/gate/install' in srv)
ok('上传上限 1024', '{singleFileUploadMb:1024}' in srv)
gate = open(os.path.join(ROOT, 'app', 'dist', 'client', 'index.html'), encoding='utf-8').read()
ok('授权页/条款页已生成', 'id="termsBox"' in gate and 'id="bootMask"' in gate)

# 造一个"旧默认"的 mcp.json（--browser chromium），验证会被改成系统默认浏览器
mcp_dir = os.path.join(HOME, '.agents', 'mcp')
os.makedirs(mcp_dir, exist_ok=True)
mcp = {
    'mcpServers': {
        'playwright': {
            'description': '浏览器自动化与页面操作',
            'command': 'npx',
            'args': ['@playwright/mcp@latest', '--headless', '--isolated', '--browser', 'chromium', '--output-dir', 'C:\\temp'],
            'timeout': 120000,
        }
    }
}
open(os.path.join(mcp_dir, 'mcp.json'), 'w', encoding='utf-8').write(json.dumps(mcp, ensure_ascii=False, indent=2))

# 启动（带独立 USERPROFILE/HOME，检测脚本会读当前用户注册表）
env = dict(os.environ, WEB_PORT='8781', REAGENT_WEB_DATA_DIR=DATA, USERPROFILE=HOME, HOME=HOME)
outf = open(r'D:\code\48reagent-for-window\build\tmp\rl060.log', 'wb')
subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-start.cmd')], env=env, stdout=outf, stderr=subprocess.STDOUT, timeout=500)
outf.close()

for _ in range(30):
    time.sleep(2)
    try:
        with urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=3) as r2:
            h = json.loads(r2.read()); break
    except Exception:
        h = None
print('  codebuddy:', h.get('version') if h else 'FAILED')
ok('模型服务 1.6.1 运行中', bool(h) and h.get('version') == '1.6.1')

try:
    with urllib.request.urlopen('https://127.0.0.1:8781/api/healthz', context=ctx, timeout=8) as r3:
        ok('工作台服务启动', r3.status == 200)
except Exception as e:
    ok('工作台服务启动', False); print('  ', e)

# 检测结果
det = subprocess.run([os.path.join(ROOT, 'runtime', 'node', 'node.exe'), os.path.join(ROOT, 'bin', 'detect-browser.mjs')],
                     capture_output=True, text=True, encoding='utf-8', errors='replace')
browser = det.stdout.strip()
print('  识别到的默认浏览器:', browser)
ok('识别结果合法', browser in ('msedge', 'chrome', 'firefox', 'chromium'))

# mcp.json 是否被改成识别结果
cfg = json.load(open(os.path.join(mcp_dir, 'mcp.json'), encoding='utf-8'))
args = cfg['mcpServers']['playwright']['args']
val = args[args.index('--browser') + 1] if '--browser' in args else None
print('  mcp.json --browser =', val)
ok('mcp.json 已改为系统默认浏览器', val == browser and browser != 'chromium')

subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
time.sleep(2)
subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'codebuddy-stop.cmd')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
time.sleep(2)
subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'])
t = time.time()
while time.time() - t < 300 and os.path.exists(ROOT):
    time.sleep(2)
ok('卸载完成', not os.path.exists(ROOT))
shutil.rmtree(DATA, ignore_errors=True)
shutil.rmtree(HOME, ignore_errors=True)
