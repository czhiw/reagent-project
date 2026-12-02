"""安装包级验证：卸载时备份数据 → 重装时恢复"""
import json, os, shutil, ssl, subprocess, time, urllib.request, urllib.error

EXE = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.6.5-x64.exe'
ROOT = r'D:\ReagentTest65'
DATA = r'D:\ReagentData65'
BACKUP = r'D:\ReagentBackup65'
WORK = r'D:\code\48reagent-for-window\build\tmp'
FAKE_LOCAL = os.path.join(WORK, 'la065')
FAKE_HOME = os.path.join(WORK, 'home065')
PORT = '8770'
CRLF = chr(13) + chr(10)
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
BASE = 'https://127.0.0.1:' + PORT


def ok(label, cond):
    print(('PASS ' if cond else 'FAIL ') + label)


def req(path, data=None, cookie=None, timeout=60):
    headers = {}
    body = None
    if data is not None:
        body = json.dumps(data).encode(); headers['Content-Type'] = 'application/json'
    if cookie:
        headers['Cookie'] = cookie
    r = urllib.request.Request(BASE + path, data=body, headers=headers)
    try:
        with urllib.request.urlopen(r, context=ctx, timeout=timeout) as resp:
            raw = resp.read().decode('utf8', 'replace')
            try:
                return resp.status, resp.headers, json.loads(raw or '{}')
            except Exception:
                return resp.status, resp.headers, {'raw': raw[:200]}
    except urllib.error.HTTPError as e:
        raw = e.read().decode('utf8', 'replace')
        try:
            return e.code, e.headers, json.loads(raw or '{}')
        except Exception:
            return e.code, e.headers, {'raw': raw[:200]}


def wait_gone(path, limit=300):
    t = time.time()
    while time.time() - t < limit and os.path.exists(path):
        time.sleep(2)


def start():
    wrapper = os.path.join(WORK, 'start065.cmd')
    lines = [
        '@echo off',
        'set "WEB_PORT=' + PORT + '"',
        'set "LOCALAPPDATA=' + FAKE_LOCAL + '"',
        'set "USERPROFILE=' + FAKE_HOME + '"',
        'set "HOME=' + FAKE_HOME + '"',
        'set "REAGENT_WEB_DATA_DIR="',
        'call "' + os.path.join(ROOT, 'bin', 'server-start.cmd') + '"',
    ]
    with open(wrapper, 'w', encoding='ascii', newline='') as fh:
        fh.write(CRLF.join(lines) + CRLF)
    env = dict(os.environ, WEB_PORT=PORT, LOCALAPPDATA=FAKE_LOCAL, USERPROFILE=FAKE_HOME, HOME=FAKE_HOME)
    env.pop('REAGENT_WEB_DATA_DIR', None)
    outf = open(os.path.join(WORK, 'rl065.log'), 'wb')
    subprocess.run(['cmd', '/c', wrapper], env=env, stdout=outf, stderr=subprocess.STDOUT, timeout=600)
    outf.close()
    return env


def stop(env):
    subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd')], env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
    time.sleep(2)
    subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'codebuddy-stop.cmd')], env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)


for p in (ROOT, DATA, BACKUP, FAKE_LOCAL, FAKE_HOME):
    shutil.rmtree(p, ignore_errors=True)
os.makedirs(FAKE_LOCAL); os.makedirs(FAKE_HOME)

print('--- 1) 安装（数据目录 D:\\ReagentData65）---')
t = time.time()
subprocess.run([EXE, '/S', '/DATADIR=' + DATA, '/D=' + ROOT])
print('   install', round(time.time() - t), 's')
ok('安装成功', os.path.isfile(os.path.join(ROOT, 'app', 'launcher.mjs')))
ok('killall.cmd 已打包', os.path.isfile(os.path.join(ROOT, 'bin', 'killall.cmd')))
ok('restore.mjs 已打包', os.path.isfile(os.path.join(ROOT, 'bin', 'restore.mjs')))

print('--- 2) 启动并产生数据 ---')
env = start()
req('/api/auth/bootstrap', {'username': 'admin', 'password': 'admin123'})
s, hh, _ = req('/api/auth/login', {'username': 'admin', 'password': 'admin123'})
cookie = hh.get('Set-Cookie', '').split(';')[0]
s, _, info = req('/api/settings/system/license/backup', cookie=cookie)
ok('备份接口可用（数据目录为安装时选择）', s == 200 and info.get('dataDir', '').lower() == DATA.lower())
print('   数据目录:', info.get('dataDir'), '| 文件数:', info.get('entries'))

s, _, bk = req('/api/settings/system/license/backup', {'targetDir': BACKUP}, cookie=cookie)
ok('通过接口备份成功', s == 200 and os.path.isfile(bk.get('file') or ''))
print('   备份包:', bk.get('file'))

stop(env)

print('--- 3) 卸载（保留数据，验证卸载不再强删）---')
subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'])
wait_gone(ROOT)
ok('已卸载', not os.path.exists(ROOT))
ok('数据目录仍在', os.path.isfile(os.path.join(DATA, 'web.db')))

print('--- 4) 重装并恢复数据 ---')
t = time.time()
subprocess.run([EXE, '/S', '/DATADIR=' + DATA, '/D=' + ROOT])
print('   reinstall', round(time.time() - t), 's')
env = start()
req('/api/auth/bootstrap', {'username': 'admin', 'password': 'admin123'})
s, hh, _ = req('/api/auth/login', {'username': 'admin', 'password': 'admin123'})
cookie2 = hh.get('Set-Cookie', '').split(';')[0]
s, _, rl = req('/api/settings/system/license/restore', {'file': bk.get('file')}, cookie=cookie2)
ok('恢复接口成功', s == 200 and rl.get('ok'))

stop(env)
env = start()
req('/api/auth/bootstrap', {'username': 'admin', 'password': 'admin123'})
s, hh, _ = req('/api/auth/login', {'username': 'admin', 'password': 'admin123'})
ok('恢复后仍可用原管理员登录', s == 200)

stop(env)
subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'])
wait_gone(ROOT)
ok('最终卸载完成', not os.path.exists(ROOT))

for p in (ROOT, DATA, BACKUP, FAKE_LOCAL, FAKE_HOME):
    shutil.rmtree(p, ignore_errors=True)
print('清理完成')
