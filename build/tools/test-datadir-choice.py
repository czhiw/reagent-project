"""验证：安装时可选数据目录（A 方案）"""
import json, os, shutil, ssl, subprocess, time, urllib.request

EXE = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.6.4-x64.exe'
ROOT = r'D:\ReagentTest64'
DATA_D = r'D:\ReagentData64'
WORK = r'D:\code\48reagent-for-window\build\tmp'
FAKE_LOCAL = os.path.join(WORK, 'la064')
FAKE_HOME = os.path.join(WORK, 'home064')
PORT = '8773'
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE


def ok(l, c): print(('PASS ' if c else 'FAIL ') + l)


def reg(name, path='HKCU:\\Software\\Reagent'):
    out = subprocess.run(['powershell', '-NoProfile', '-Command',
                          "(Get-ItemProperty '%s' -Name %s -ErrorAction SilentlyContinue).%s" % (path, name, name)],
                         capture_output=True, text=True)
    return out.stdout.strip()


def env_reg(name):
    return reg(name, 'HKCU:\\Environment')


def wait_gone(path, limit=300):
    t = time.time()
    while time.time() - t < limit and os.path.exists(path):
        time.sleep(2)


def start_server():
    """用干净的用户环境启动，证明数据不落在默认 C 盘位置"""
    wrapper = os.path.join(WORK, 'start064.cmd')
    with open(wrapper, 'w', encoding='ascii', newline='\r\n') as fh:
        fh.write('@echo off\r\n'
                 'set "WEB_PORT=%s"\r\n'
                 'set "LOCALAPPDATA=%s"\r\n'
                 'set "USERPROFILE=%s"\r\n'
                 'set "HOME=%s"\r\n'
                 'set "REAGENT_WEB_DATA_DIR="\r\n'
                 'call "%s\\bin\\server-start.cmd"\r\n' % (PORT, FAKE_LOCAL, FAKE_HOME, FAKE_HOME, ROOT))
    env = dict(os.environ, WEB_PORT=PORT, LOCALAPPDATA=FAKE_LOCAL, USERPROFILE=FAKE_HOME, HOME=FAKE_HOME)
    env.pop('REAGENT_WEB_DATA_DIR', None)
    outf = open(os.path.join(WORK, 'rl064.log'), 'wb')
    subprocess.run(['cmd', '/c', wrapper], env=env, stdout=outf, stderr=subprocess.STDOUT, timeout=600)
    outf.close()
    return env


shutil.rmtree(ROOT, ignore_errors=True)
shutil.rmtree(DATA_D, ignore_errors=True)
shutil.rmtree(FAKE_LOCAL, ignore_errors=True)
shutil.rmtree(FAKE_HOME, ignore_errors=True)
os.makedirs(FAKE_LOCAL); os.makedirs(FAKE_HOME)
subprocess.run(['powershell', '-NoProfile', '-Command',
                "Remove-ItemProperty 'HKCU:\\Environment' -Name REAGENT_WEB_DATA_DIR -ErrorAction SilentlyContinue; Remove-Item 'HKCU:\\Software\\Reagent' -Recurse -ErrorAction SilentlyContinue"])

print('--- 1) 静默安装到 D 盘，数据目录指定 D:\\ReagentData64 ---')
t = time.time()
r = subprocess.run([EXE, '/S', '/DATADIR=' + DATA_D, '/D=' + ROOT])  # /D= 必须最后
print('  install', r.returncode, round(time.time() - t), 's')
ok('数据目录已创建', os.path.isdir(DATA_D))
ok('注册表记录 DataDir', reg('DataDir') == DATA_D)
print('   HKCU\\Environment REAGENT_WEB_DATA_DIR =', env_reg('REAGENT_WEB_DATA_DIR'))
ok('用户环境变量已写入（供自启/快捷方式使用）', env_reg('REAGENT_WEB_DATA_DIR') == DATA_D)
ok('默认 C 盘位置未被使用', not os.path.isdir(os.path.join(FAKE_LOCAL, 'Reagent', 'data')))

print('--- 2) 启动服务，数据应落在所选目录 ---')
env = start_server()
try:
    with urllib.request.urlopen('https://127.0.0.1:%s/api/healthz' % PORT, context=ctx, timeout=10) as resp:
        print('   工作台:', resp.status)
except Exception as e:
    print('   工作台: FAILED', e)
ok('所选目录里生成了 web.db', os.path.isfile(os.path.join(DATA_D, 'web.db')))
print('   目录内容:', sorted(os.listdir(DATA_D))[:8])
ok('C 盘默认位置仍为空', not os.path.isdir(os.path.join(FAKE_LOCAL, 'Reagent', 'data')))
ok('技能目录仍在用户目录（.agents）', os.path.isdir(os.path.join(FAKE_HOME, '.agents')))

subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd')], env=env,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
time.sleep(2)
subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'codebuddy-stop.cmd')], env=env,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)

print('--- 3) 覆盖安装（不带 /DATADIR）：应沿用上次的目录 ---')
t = time.time()
subprocess.run([EXE, '/S', '/D=' + ROOT])
print('  reinstall', round(time.time() - t), 's')
ok('覆盖安装后 DataDir 不变', reg('DataDir') == DATA_D)
ok('数据仍在（web.db 未丢）', os.path.isfile(os.path.join(DATA_D, 'web.db')))

print('--- 4) 卸载：删环境变量与注册表，保留数据 ---')
subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'])
wait_gone(ROOT)
ok('程序已卸载', not os.path.exists(ROOT))
ok('环境变量已清理', env_reg('REAGENT_WEB_DATA_DIR') == '')
ok('注册表已清理', reg('DataDir') == '')
ok('数据目录保留', os.path.isfile(os.path.join(DATA_D, 'web.db')))

print('--- 5) 默认安装（不带 /DATADIR）：回到 %LOCALAPPDATA%\\Reagent\\data ---')
t = time.time()
subprocess.run([EXE, '/S', '/D=' + ROOT])
print('  install', round(time.time() - t), 's')
default_dir = os.path.join(FAKE_LOCAL, 'Reagent', 'data')
ok('默认数据目录 = 当前用户的 LOCALAPPDATA', reg('DataDir').lower() == os.path.join(os.environ['LOCALAPPDATA'], 'Reagent', 'data').lower())
subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'])
wait_gone(ROOT)

for p in (FAKE_LOCAL, FAKE_HOME):
    shutil.rmtree(p, ignore_errors=True)
shutil.rmtree(DATA_D, ignore_errors=True)
subprocess.run(['powershell', '-NoProfile', '-Command',
                "Remove-ItemProperty 'HKCU:\\Environment' -Name REAGENT_WEB_DATA_DIR -ErrorAction SilentlyContinue; Remove-Item 'HKCU:\\Software\\Reagent' -Recurse -ErrorAction SilentlyContinue"])
print('清理完成')
