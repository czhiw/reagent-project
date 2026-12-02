import subprocess, os, time, json, shutil, urllib.request

EXE = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.2.8-x64.exe'
ROOT = r'C:\Users\admin\AppData\Local\Programs\Reagent'
DATA = r'D:\code\48reagent-for-window\build\tmp\d028'
TMP = r'D:\code\48reagent-for-window\build\tmp'

def ok(label, cond):
    print(('PASS ' if cond else 'FAIL ') + label)

def run_script(cmd_text, env=None, timeout=200):
    path = os.path.join(TMP, 't_run.cmd')
    with open(path, 'wb') as fh:
        fh.write(cmd_text.replace('\n', '\r\n').encode('ascii'))
    out = os.path.join(TMP, 't_run.log')
    with open(out, 'wb') as fh:
        p = subprocess.run(['cmd', '/c', path], stdout=fh, stderr=subprocess.STDOUT, timeout=timeout, env=env)
    return p.returncode, open(out, 'rb').read().decode('gbk', 'replace')

shutil.rmtree(DATA, ignore_errors=True)
t = time.time()
r = subprocess.run([EXE, '/S'])
print('install', r.returncode, round(time.time() - t), 's')

# ---- 文件层面 ----
ok('内置 git 目录', os.path.isfile(os.path.join(ROOT, 'runtime', 'git', 'cmd', 'git.exe')))
ok('内置 bash', os.path.isfile(os.path.join(ROOT, 'runtime', 'git', 'usr', 'bin', 'bash.exe')))

gate = open(os.path.join(ROOT, 'app', 'dist', 'client', 'index.html'), encoding='utf-8').read()
ok('管理员密码已预填 admin123', 'value="admin123"' in gate)
ok('步骤2文案提示默认值', '默认账号密码已填好' in gate)

rd = open(os.path.join(ROOT, 'README.txt'), encoding='utf-8', errors='replace').read()
ok('README 有 Git 章节', '内置 Git（bash 环境）' in rd)
ok('README 不再把 Git 列为可选组件', 'Git        —— 智能体引擎' not in rd)

# ---- 运行层面：用安装目录的 env 跑 git/bash ----
script = r'''@echo off
call "%s\bin\env.cmd"
echo PATH_FIRST_BASH:
where bash.exe
echo ---- git
git --version
echo ---- bash
bash.exe -lc "echo BASH_OK; git --version"
echo ---- repo ops
cd /d "%%TEMP%%"
rmdir /s /q rgtest 2>nul
mkdir rgtest
cd rgtest
git init -q .
git config user.email a@b.c
git config user.name tester
echo hello > a.txt
git add . >nul
git commit -qm init >nul
git log --oneline
''' % ROOT
code, out = run_script(script, timeout=300)
print('  --- 运行输出 ---')
for line in out.strip().splitlines()[:14]:
    print('   ', line)
ok('安装后 git --version 正常', 'git version 2.56' in out)
ok('安装后 bash 可用', 'BASH_OK' in out)
ok('git 仓库操作正常', 'init' in out and 'hello' not in out.split('git log')[-1])
ok('PATH 优先使用内置 bash', (os.path.join(ROOT, 'runtime', 'git', 'usr', 'bin', 'bash.exe')).lower() in out.lower())

# ---- 启动服务 + 模型接口 ----
env = dict(os.environ, WEB_PORT='8789', REAGENT_WEB_DATA_DIR=DATA)
outf = open(os.path.join(TMP, 'run-out.log'), 'wb')
subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-start.cmd')], env=env, stdout=outf, stderr=subprocess.STDOUT, timeout=400)
outf.close()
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
