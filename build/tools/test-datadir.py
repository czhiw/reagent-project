"""验证：安装到 D 盘时，各类数据实际落在哪里"""
import json, os, shutil, ssl, subprocess, time, urllib.request

EXE = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.6.3-x64.exe'
ROOT = r'D:\ReagentTest'                      # 装到 D 盘
WORK = r'D:\code\48reagent-for-window\build\tmp'
FAKE_LOCAL = os.path.join(WORK, 'la063')      # 冒充 %LOCALAPPDATA%
FAKE_HOME = os.path.join(WORK, 'home063')     # 冒充 %USERPROFILE%
PORT = '8774'
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE


def ok(l, c): print(('PASS ' if c else 'FAIL ') + l)


def tree(path, depth=2, prefix=''):
    if not os.path.isdir(path): return []
    out = []
    for name in sorted(os.listdir(path))[:12]:
        full = os.path.join(path, name)
        out.append(prefix + name + ('/' if os.path.isdir(full) else ''))
        if os.path.isdir(full) and depth > 1:
            out += tree(full, depth - 1, prefix + '  ')
    return out


shutil.rmtree(ROOT, ignore_errors=True)
shutil.rmtree(FAKE_LOCAL, ignore_errors=True)
shutil.rmtree(FAKE_HOME, ignore_errors=True)
os.makedirs(FAKE_LOCAL); os.makedirs(FAKE_HOME)

t = time.time()
subprocess.run([EXE, '/S', '/D=' + ROOT])
print('install ->', ROOT, round(time.time() - t), 's')
ok('安装到 D 盘', os.path.isfile(os.path.join(ROOT, 'app', 'launcher.mjs')))

wrapper = os.path.join(WORK, 'start063.cmd')
with open(wrapper, 'w', encoding='ascii', newline='\r\n') as fh:
    fh.write('@echo off\r\n'
             'set "WEB_PORT=%s"\r\n'
             'set "LOCALAPPDATA=%s"\r\n'
             'set "USERPROFILE=%s"\r\n'
             'set "HOME=%s"\r\n'
             'call "%s\\bin\\server-start.cmd"\r\n' % (PORT, FAKE_LOCAL, FAKE_HOME, FAKE_HOME, ROOT))

env = dict(os.environ, WEB_PORT=PORT, LOCALAPPDATA=FAKE_LOCAL, USERPROFILE=FAKE_HOME, HOME=FAKE_HOME)
env.pop('REAGENT_WEB_DATA_DIR', None)
outf = open(os.path.join(WORK, 'rl063.log'), 'wb')
subprocess.run(['cmd', '/c', wrapper], env=env, stdout=outf, stderr=subprocess.STDOUT, timeout=600)
outf.close()

try:
    with urllib.request.urlopen('https://127.0.0.1:%s/api/healthz' % PORT, context=ctx, timeout=8) as r:
        print('  工作台:', r.status)
except Exception as e:
    print('  工作台: FAILED', e)

DATA = os.path.join(FAKE_LOCAL, 'Reagent', 'data')
print('\n=== 数据目录 %LOCALAPPDATA%\\Reagent\\data ===')
print('\n'.join(tree(DATA, 2)) or '  (不存在)')
ok('数据目录在 LOCALAPPDATA（未跟着安装盘走）', os.path.isdir(DATA))
ok('会话/项目/工作区在数据目录', os.path.isdir(os.path.join(DATA, 'user')) or os.path.isdir(os.path.join(DATA, 'sessions')))
ok('数据库 web.db 在数据目录', os.path.isfile(os.path.join(DATA, 'web.db')))

print('\n=== 安装目录里新增的写入（codebuddy 配置/日志） ===')
print('\n'.join(tree(os.path.join(ROOT, 'codebuddy', 'config'), 2)) or '  (空)')
print('\n'.join(tree(os.path.join(ROOT, 'codebuddy', 'logs'), 1)) or '  (空)')
ok('codebuddy 配置/密钥在安装目录', os.path.isfile(os.path.join(ROOT, 'codebuddy', 'config', 'config.json'))
   or os.path.isdir(os.path.join(ROOT, 'codebuddy', 'config')))

print('\n=== 用户主目录（%USERPROFILE%） ===')
print('\n'.join(tree(FAKE_HOME, 2)) or '  (空)')
ok('.agents（技能/MCP）在用户目录', os.path.isdir(os.path.join(FAKE_HOME, '.agents')))

subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd')], env=env,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
time.sleep(2)
subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'codebuddy-stop.cmd')], env=env,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
time.sleep(1)
subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'])
t = time.time()
while time.time() - t < 300 and os.path.exists(ROOT):
    time.sleep(2)
ok('卸载完成', not os.path.exists(ROOT))
print('  卸载后数据目录是否保留:', os.path.isdir(DATA))
for p in (FAKE_LOCAL, FAKE_HOME):
    shutil.rmtree(p, ignore_errors=True)
