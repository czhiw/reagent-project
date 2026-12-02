"""v0.6.6 验证（假设已安装）：内置技能 + 内置签到工具"""
import json, os, ssl, subprocess, sys, time, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _safedir import test_dir

ROOT = test_dir(r'D:\ReagentTest66', kind='install')
DATA = test_dir(r'D:\ReagentTestData66', kind='data')
WORK = r'D:\code\48reagent-for-window\build\tmp'
FAKE_LOCAL = os.path.join(WORK, 'la066')
FAKE_HOME = os.path.join(WORK, 'home066')
PORT = '8769'
CRLF = chr(13) + chr(10)
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
BASE = 'https://127.0.0.1:' + PORT
os.makedirs(FAKE_LOCAL, exist_ok=True)
os.makedirs(FAKE_HOME, exist_ok=True)


def ok(label, cond):
    print(('PASS ' if cond else 'FAIL ') + label)


print('--- 1) 内置技能 handwritten-table-ocr ---')
skill = os.path.join(ROOT, 'skills', 'handwritten-table-ocr')
ok('技能目录已打包', os.path.isdir(skill))
ok('SKILL.md', os.path.isfile(os.path.join(skill, 'SKILL.md')))
for f in ('scripts/measure_glyphs.py', 'scripts/bypass_2000.py', 'scripts/make_sheet_xlsx.py',
          'references/image-resolution.md', 'assets/example-spec.json'):
    ok('  ' + f, os.path.isfile(os.path.join(skill, f)))
md = open(os.path.join(skill, 'SKILL.md'), encoding='utf8').read()
ok('front-matter name', 'name: handwritten-table-ocr' in md)

print('--- 2) 内置签到工具 ---')
tool = os.path.join(ROOT, 'tools', 'workbuddy-auto-signin')
ok('工具目录', os.path.isdir(tool))
ok('signin.py', os.path.isfile(os.path.join(tool, 'signin.py')))
ok('qoder_signin.py', os.path.isfile(os.path.join(tool, 'qoder_signin.py')))
ok('启动器 workbuddy-signin.cmd', os.path.isfile(os.path.join(ROOT, 'bin', 'workbuddy-signin.cmd')))
lnk = os.path.join(os.environ['APPDATA'], 'Microsoft', 'Windows', 'Start Menu', 'Programs', 'Reagent', '每日签到（积分领取）.lnk')
ok('开始菜单快捷方式', os.path.isfile(lnk))

print('--- 3) 签到脚本可运行（doctor，不联网）---')
env = dict(os.environ, WEB_PORT=PORT, LOCALAPPDATA=FAKE_LOCAL, USERPROFILE=FAKE_HOME, HOME=FAKE_HOME,
           REAGENT_WEB_DATA_DIR=DATA)
r = subprocess.run([os.path.join(ROOT, 'runtime', 'python', 'python.exe'),
                    os.path.join(tool, 'signin.py'), 'doctor'],
                   capture_output=True, text=True, encoding='utf8', errors='replace', env=env, timeout=180)
print('   doctor:', (r.stdout or '').strip()[:200])
# 测试用假 LOCALAPPDATA，没有 WorkBuddy 凭据时 signin.py 返回 NO_AUTH（exit=2），属预期行为
_out = (r.stdout or '')
_ok = ('result' in _out) and (r.returncode == 0 or 'NO_AUTH' in _out)
ok('doctor 可运行且给出结果（NO_AUTH 亦属正常）', _ok)

print('--- 4) OCR 技能依赖 ---')
r2 = subprocess.run([os.path.join(ROOT, 'runtime', 'python', 'python.exe'), '-c',
                     'import openpyxl,numpy,PIL,xlsxwriter;print("deps ok")'],
                    capture_output=True, text=True, encoding='utf8', errors='replace', timeout=120)
ok('openpyxl/numpy/PIL/xlsxwriter 齐全', 'deps ok' in (r2.stdout or ''))

print('--- 5) 启动工作台 + 技能同步 ---')
wrapper = os.path.join(WORK, 'start066.cmd')
lines = ['@echo off', 'set "WEB_PORT=' + PORT + '"',
         'set "LOCALAPPDATA=' + FAKE_LOCAL + '"',
         'set "USERPROFILE=' + FAKE_HOME + '"', 'set "HOME=' + FAKE_HOME + '"',
         'set "REAGENT_WEB_DATA_DIR=' + DATA + '"',
         'call "' + os.path.join(ROOT, 'bin', 'server-start.cmd') + '"']
open(wrapper, 'w', encoding='ascii', newline='').write(CRLF.join(lines) + CRLF)
outf = open(os.path.join(WORK, 'rl066.log'), 'wb')
subprocess.run(['cmd', '/c', wrapper], env=env, stdout=outf, stderr=subprocess.STDOUT, timeout=600)
outf.close()

user_skill = os.path.join(FAKE_HOME, '.agents', 'skills', 'handwritten-table-ocr')
ok('同步到 ~/.agents/skills', os.path.isdir(user_skill))
ok('同步后 SKILL.md', os.path.isfile(os.path.join(user_skill, 'SKILL.md')))
ok('同步了 scripts/', os.path.isfile(os.path.join(user_skill, 'scripts', 'measure_glyphs.py')))
ok('同步了 skills/ 里的 skill-creator', os.path.isdir(os.path.join(FAKE_HOME, '.agents', 'skills', 'skill-creator')))

try:
    with urllib.request.urlopen(BASE + '/api/healthz', context=ctx, timeout=10) as resp:
        ok('工作台启动正常', resp.status == 200)
except Exception as e:
    ok('工作台启动正常', False); print('   ', e)

subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd')], env=env,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
time.sleep(2)
subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'codebuddy-stop.cmd')], env=env,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
print('已停止服务')
