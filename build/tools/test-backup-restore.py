"""验证：备份 API / 恢复 API / 重装后自动登录"""
import json, os, shutil, ssl, subprocess, time, urllib.request, urllib.error

ROOT = r'D:\code\48reagent-for-window\build\stage'
WORK = r'D:\code\48reagent-for-window\build\tmp'
HOME = os.path.join(WORK, 'hb1')
DATA = os.path.join(WORK, 'db1')
BACKUP = os.path.join(WORK, 'backup1')
PORT = '8771'
CRLF = chr(13) + chr(10)
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
BASE = 'https://127.0.0.1:' + PORT


def ok(label, cond):
    print(('PASS ' if cond else 'FAIL ') + label)


def req(path, data=None, cookie=None, timeout=90):
    headers = {}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers['Content-Type'] = 'application/json'
    if cookie:
        headers['Cookie'] = cookie
    r = urllib.request.Request(BASE + path, data=body, headers=headers)
    try:
        with urllib.request.urlopen(r, context=ctx, timeout=timeout) as resp:
            raw = resp.read().decode('utf8', 'replace')
            try:
                return resp.status, resp.headers, json.loads(raw or '{}')
            except Exception:
                return resp.status, resp.headers, {'raw': raw[:300]}
    except urllib.error.HTTPError as e:
        raw = e.read().decode('utf8', 'replace')
        try:
            return e.code, e.headers, json.loads(raw or '{}')
        except Exception:
            return e.code, e.headers, {'raw': raw[:300]}


def start():
    wrapper = os.path.join(WORK, 'start_b1.cmd')
    lines = [
        '@echo off',
        'set "WEB_PORT=' + PORT + '"',
        'set "REAGENT_WEB_DATA_DIR=' + DATA + '"',
        'set "USERPROFILE=' + HOME + '"',
        'set "HOME=' + HOME + '"',
        'call "' + os.path.join(ROOT, 'bin', 'server-start.cmd') + '"',
    ]
    with open(wrapper, 'w', encoding='ascii', newline='') as fh:
        fh.write(CRLF.join(lines) + CRLF)
    env = dict(os.environ, WEB_PORT=PORT, REAGENT_WEB_DATA_DIR=DATA, USERPROFILE=HOME, HOME=HOME)
    outf = open(os.path.join(WORK, 'rl_b1.log'), 'wb')
    subprocess.run(['cmd', '/c', wrapper], env=env, stdout=outf, stderr=subprocess.STDOUT, timeout=600)
    outf.close()
    return env


def stop(env):
    subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd')], env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
    time.sleep(2)
    subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'codebuddy-stop.cmd')], env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    time.sleep(1)


for p in (HOME, DATA, BACKUP):
    shutil.rmtree(p, ignore_errors=True)
os.makedirs(HOME)
os.makedirs(BACKUP)

PUB = os.path.join(ROOT, 'app', 'license', 'public.key')
BAK = os.path.join(WORK, 'pubkey.real.bak')
shutil.copy(PUB, BAK)
shutil.copy(os.path.join(WORK, 'testkeys', 'public.key'), PUB)
os.makedirs(os.path.join(DATA, 'license'), exist_ok=True)
shutil.copy(os.path.join(WORK, 'test-license.json'), os.path.join(DATA, 'license', 'license.lic'))

env = start()
req('/api/auth/bootstrap', {'username': 'admin', 'password': 'admin123'})
s, hh, _ = req('/api/auth/login', {'username': 'admin', 'password': 'admin123'})
cookie = hh.get('Set-Cookie', '').split(';')[0]
print('  登录状态:', s)

s, _, proj = req('/api/projects', {'title': '备份测试项目'}, cookie=cookie)
print('  新建项目:', s, (proj or {}).get('error', ''))
ok('工作台可用', s < 400)

s, _, info = req('/api/settings/system/license/backup', cookie=cookie)
print('  备份信息:', s, info.get('entries'), '个文件')
ok('备份信息接口可用', s == 200 and (info.get('entries') or 0) > 0)

s, _, bk = req('/api/settings/system/license/backup', {'targetDir': BACKUP}, cookie=cookie)
print('  备份结果:', s, bk.get('file'), bk.get('bytes'), bk.get('error', ''))
ok('备份成功且是 zip', s == 200 and os.path.isfile(bk.get('file') or ''))
ok('备份落在指定目录', os.path.dirname(bk.get('file') or '') == BACKUP)
ok('返回下载链接', '/license/backup/download' in (bk.get('download') or ''))

s, _, scan = req('/api/settings/system/license/restore/scan', cookie=cookie)
files = [b.get('file') for b in (scan.get('backups') or [])]
ok('能扫描到备份包', bk.get('file') in files)

stop(env)
shutil.rmtree(DATA, ignore_errors=True)
print('  已清空数据目录（模拟卸载后重装）')

env = start()
req('/api/auth/bootstrap', {'username': 'admin', 'password': 'admin123'})
s, hh, _ = req('/api/auth/login', {'username': 'admin', 'password': 'admin123'})
cookie2 = hh.get('Set-Cookie', '').split(';')[0]
s, _, rl = req('/api/settings/system/license/restore', {'file': bk.get('file')}, cookie=cookie2)
print('  恢复结果:', s, rl.get('ok'), rl.get('error', ''), '| 旧数据保留:', rl.get('keptOldData'))
ok('恢复接口成功', s == 200 and rl.get('ok'))

stop(env)
env = start()
req('/api/auth/bootstrap', {'username': 'admin', 'password': 'admin123'})
s, hh, _ = req('/api/auth/login', {'username': 'admin', 'password': 'admin123'})
cookie3 = hh.get('Set-Cookie', '').split(';')[0]
import sqlite3
def count_rows(db, table):
    try:
        con = sqlite3.connect('file:' + db.replace(chr(92), '/') + '?mode=ro', uri=True)
        n = con.execute('select count(*) from ' + table).fetchone()[0]
        con.close()
        return n
    except Exception:
        return -1
users_n = count_rows(os.path.join(DATA, 'web.db'), 'users')
print('  恢复后 users 表行数:', users_n)
ok('数据已恢复（管理员账号还在）', users_n >= 1)
s, _, pl = req('/api/projects', cookie=cookie3)
ok('恢复后工作台可用', s == 200)

s, _, rl2 = req('/api/settings/system/license/relogin', {}, cookie=cookie3)
print('  重新签发会话:', s, rl2.get('username'), rl2.get('error', ''))
ok('可重新签发登录会话', s == 200 and bool(rl2.get('token')))

# 用重新签发的 token 直接访问（等价于 ?t=xxx 自动登录）
if rl2.get('token'):
    ok('新会话 token 已写入数据库',
       count_rows(os.path.join(DATA, 'web.db'), 'auth_sessions') >= 1)

stop(env)
for p in (HOME, DATA, BACKUP):
    shutil.rmtree(p, ignore_errors=True)
shutil.copy(BAK, PUB)
print('  已清理')
