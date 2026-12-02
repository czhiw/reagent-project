"""v0.6.6 验证：内置技能 handwritten-table-ocr + 内置签到工具

注意：DATA 必须是 ReagentTestData* 专用目录，绝不能指向 REAGENT_WEB_DATA_DIR
指向的真实数据目录（2026-11-09 曾因此删掉真实会话记录）。
"""
import json, os, shutil, ssl, subprocess, sys, time, urllib.request, urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _safedir import test_dir, rmtree_test
from _envguard import snapshot_env, restore_env, guarded_install_env

EXE = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.6.6-x64.exe'
ROOT = test_dir(r'D:\ReagentTest66', kind='install')
DATA = test_dir(r'D:\ReagentTestData66', kind='data')
WORK = r'D:\code\48reagent-for-window\build\tmp'
FAKE_LOCAL = os.path.join(WORK, 'la066')
FAKE_HOME = os.path.join(WORK, 'home066')
PORT = '8769'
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


for p, k in ((ROOT, 'install'), (DATA, 'data')):
    rmtree_test(p, kind=k)  # 带白名单校验；动真实目录会直接中止
for p in (FAKE_LOCAL, FAKE_HOME):
    shutil.rmtree(p, ignore_errors=True)   # 都在 build\tmp 下
os.makedirs(FAKE_LOCAL); os.makedirs(FAKE_HOME)
test_dir(DATA, kind='data', mark=True)     # 建立并打测试标记，后续删除才放行

print('--- 1) 静默安装 ---')
ENV_SNAP = snapshot_env()          # 安装器会改写/卸载器会删除 HKCU 里的 REAGENT_WEB_DATA_DIR
INSTALL_ENV = guarded_install_env(PORT)   # killall 只处理测试端口，绝不碰宿主 8787
try:
    subprocess.run(['powershell', '-NoProfile', '-Command',
                    "Start-Process -FilePath '%s' -ArgumentList '/S','/DATADIR=%s','/D=%s' -Wait" % (EXE, DATA, ROOT)],
                   env=INSTALL_ENV, timeout=900)
finally:
    pass
ok('安装成功', os.path.isfile(os.path.join(ROOT, 'app', 'launcher.mjs')))

print('--- 2) 内置技能 handwritten-table-ocr ---')
skill_dst = os.path.join(ROOT, 'skills', 'handwritten-table-ocr')
ok('技能目录已打包', os.path.isdir(skill_dst))
ok('SKILL.md 存在', os.path.isfile(os.path.join(skill_dst, 'SKILL.md')))
for f in ('scripts/measure_glyphs.py', 'scripts/bypass_2000.py', 'scripts/make_sheet_xlsx.py',
          'references/image-resolution.md', 'assets/example-spec.json'):
    ok('  ' + f, os.path.isfile(os.path.join(skill_dst, f)))
skill_md = open(os.path.join(skill_dst, 'SKILL.md'), encoding='utf8').read()
ok('front-matter 含 name', 'name: handwritten-table-ocr' in skill_md)

print('--- 3) 内置签到工具 ---')
tool = os.path.join(ROOT, 'tools', 'workbuddy-auto-signin')
ok('工具目录已打包', os.path.isdir(tool))
ok('signin.py', os.path.isfile(os.path.join(tool, 'signin.py')))
ok('qoder_signin.py', os.path.isfile(os.path.join(tool, 'qoder_signin.py')))
ok('启动器 bin\\workbuddy-signin.cmd', os.path.isfile(os.path.join(ROOT, 'bin', 'workbuddy-signin.cmd')))
ok('开始菜单快捷方式', os.path.isfile(os.path.join(
    os.environ['APPDATA'], 'Microsoft', 'Windows', 'Start Menu', 'Programs', 'Reagent', '每日签到（积分领取）.lnk')))

print('--- 4) 签到脚本可用（doctor，不联网）---')
env = dict(os.environ, WEB_PORT=PORT, LOCALAPPDATA=FAKE_LOCAL, USERPROFILE=FAKE_HOME, HOME=FAKE_HOME)
r = subprocess.run([os.path.join(ROOT, 'runtime', 'python', 'python.exe'),
                    os.path.join(tool, 'signin.py'), 'doctor'],
                   capture_output=True, text=True, encoding='utf8', errors='replace', env=env, timeout=180)
out = (r.stdout or '').strip()
print('   doctor:', out[:180])
ok('doctor 可运行', r.returncode == 0 and ('AUTH_READY' in out or 'NEED' in out.upper() or 'auth' in out.lower()))

print('--- 5) 启动工作台，技能同步到用户目录 ---')
wrapper = os.path.join(WORK, 'start066.cmd')
lines = ['@echo off', 'set "WEB_PORT=' + PORT + '"',
         'set "LOCALAPPDATA=' + FAKE_LOCAL + '"',
         'set "USERPROFILE=' + FAKE_HOME + '"', 'set "HOME=' + FAKE_HOME + '"',
         'set "REAGENT_WEB_DATA_DIR=' + DATA + '"',
         'call "' + os.path.join(ROOT, 'bin', 'server-start.cmd') + '"']
open(wrapper, 'w', encoding='ascii', newline='').write(CRLF.join(lines) + CRLF)
env2 = dict(env, REAGENT_WEB_DATA_DIR=DATA)
outf = open(os.path.join(WORK, 'rl066.log'), 'wb')
subprocess.run(['cmd', '/c', wrapper], env=env2, stdout=outf, stderr=subprocess.STDOUT, timeout=600)
outf.close()

user_skill = os.path.join(FAKE_HOME, '.agents', 'skills', 'handwritten-table-ocr')
ok('已同步到 ~/.agents/skills', os.path.isdir(user_skill))
ok('同步后 SKILL.md 存在', os.path.isfile(os.path.join(user_skill, 'SKILL.md')))
ok('同步了 scripts 子目录', os.path.isfile(os.path.join(user_skill, 'scripts', 'measure_glyphs.py')))

try:
    with urllib.request.urlopen(BASE + '/api/healthz', context=ctx, timeout=10) as resp:
        ok('工作台可启动', resp.status == 200)
except Exception as e:
    ok('工作台可启动', False); print('   ', e)

print('--- 6) OCR 技能脚本可运行（bundled python）---')
r2 = subprocess.run([os.path.join(ROOT, 'runtime', 'python', 'python.exe'), '-c',
                     'import openpyxl, numpy, PIL; print("deps ok")'],
                    capture_output=True, text=True, encoding='utf8', errors='replace', timeout=120)
ok('技能依赖齐全（openpyxl/numpy/PIL）', 'deps ok' in (r2.stdout or ''))

subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd')], env=env2,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
time.sleep(2)
subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'codebuddy-stop.cmd')], env=env2,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)

print('--- 7) 卸载 ---')
subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'], env=INSTALL_ENV, timeout=600)
wait_gone(ROOT)
ok('卸载完成', not os.path.exists(ROOT))
restore_env(ENV_SNAP)              # 还原宿主的数据目录指向（卸载器会删掉它）

for p, k in ((ROOT, 'install'), (DATA, 'data')):
    rmtree_test(p, kind=k)
for p in (FAKE_LOCAL, FAKE_HOME):
    shutil.rmtree(p, ignore_errors=True)
print('清理完成')
