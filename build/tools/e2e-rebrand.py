import subprocess, os, time, json, shutil, urllib.request, re

EXE = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.2.7-x64.exe'
ROOT = r'C:\Users\admin\AppData\Local\Programs\Reagent'
DATA = r'D:\code\48reagent-for-window\build\tmp\d027'
TMP = r'D:\code\48reagent-for-window\build\tmp'

def ok(label, cond):
    print(('PASS ' if cond else 'FAIL ') + label)

shutil.rmtree(DATA, ignore_errors=True)
t = time.time()
r = subprocess.run([EXE, '/S'])
print('install', r.returncode, round(time.time() - t), 's')

# ---- 文案检查 ----
adm = open(os.path.join(ROOT, 'codebuddy', 'frontend', 'admin.html'), encoding='utf-8', errors='replace').read()
ok('管理面板无 CodeBuddy 字样', 'CodeBuddy' not in adm)
ok('管理面板标题为「模型管理面板」', '<title>模型管理面板</title>' in adm and '模型管理面板' in adm)
ok('积分用量页仍在', 'data-reagent-usage-page' in adm and 'usageFrame' in adm)

gate = open(os.path.join(ROOT, 'app', 'dist', 'client', 'index.html'), encoding='utf-8').read()
ok('授权页无 CodeBuddy 字样', 'CodeBuddy' not in gate)
ok('按钮文案为「打开模型认证页面（扫码登录）」', '打开模型认证页面（扫码登录）' in gate)
ok('提示为「模型管理面板」', '模型管理面板：<b>http://127.0.0.1:8001/</b>' in gate)

onboard = open(os.path.join(ROOT, 'bin', 'onboard.mjs'), encoding='utf-8').read()
ok('引导服务不再打开 8001 面板', "openInBrowser(CB + '/')" not in onboard)
ok('模型描述已去品牌', "description: '模型自动配置'" in onboard)

rd = open(os.path.join(ROOT, 'README.txt'), encoding='utf-8', errors='replace').read()
ok('README 无 CodeBuddy 字样', 'CodeBuddy' not in rd)

sm = r'C:\Users\admin\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Reagent'
shortcuts = os.listdir(sm) if os.path.isdir(sm) else []
print('  快捷方式:', shortcuts)
ok('开始菜单有「模型管理面板」', any('模型管理面板' in s for s in shortcuts))
ok('开始菜单无 CodeBuddy 快捷方式', not any('CodeBuddy' in s for s in shortcuts))

# ---- 运行检查 ----
env = dict(os.environ, WEB_PORT='8790', REAGENT_WEB_DATA_DIR=DATA)
out = open(os.path.join(TMP, 'run-out.log'), 'wb')
subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-start.cmd')], env=env, stdout=out, stderr=subprocess.STDOUT, timeout=400)
out.close()
time.sleep(2)
try:
    req = urllib.request.Request('http://127.0.0.1:8001/codebuddy/v1/models', headers={'Authorization': 'Bearer admin123'})
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read())
    ok('模型接口 22 个', len(data.get('data', [])) == 22)
except Exception as e:
    ok('模型接口', False); print('  ', e)

subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
time.sleep(2)
subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'])
t = time.time()
while time.time() - t < 300 and os.path.exists(ROOT):
    time.sleep(2)
ok('卸载完成', not os.path.exists(ROOT))
shutil.rmtree(DATA, ignore_errors=True)
