import os, shutil, subprocess, time

EXE = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.6.2-x64.exe'
ROOT = r'C:\Users\admin\AppData\Local\Programs\Reagent'
DATA = r'D:\code\48reagent-for-window\build\tmp\g062'
TMP = r'D:\code\48reagent-for-window\build\tmp'

def ok(l, c): print(('PASS ' if c else 'FAIL ') + l)

shutil.rmtree(DATA, ignore_errors=True)
t = time.time()
r = subprocess.run([EXE, '/S'])
print('install', r.returncode, round(time.time() - t), 's')

ok('runtime/git 存在', os.path.isfile(os.path.join(ROOT, 'runtime', 'git', 'cmd', 'git.exe')))
ok('runtime/git/usr/bin/bash.exe', os.path.isfile(os.path.join(ROOT, 'runtime', 'git', 'usr', 'bin', 'bash.exe')))
ok('runtime/py311（模型服务用）', os.path.isfile(os.path.join(ROOT, 'runtime', 'py311', 'python.exe')))
ok('runtime/python（文档处理用）', os.path.isfile(os.path.join(ROOT, 'runtime', 'python', 'python.exe')))

# 用安装目录的 env 跑 git / bash
script = os.path.join(TMP, 'gitcheck.cmd')
with open(script, 'wb') as fh:
    fh.write(('\r\n'.join([
        '@echo off',
        'call "%s\\bin\\env.cmd"' % ROOT,
        'echo --- where git ---',
        'where git.exe',
        'echo --- where bash ---',
        'where bash.exe',
        'echo --- git version ---',
        'git --version',
        'echo --- bash + git ---',
        'bash.exe -lc "echo BASH_OK; git --version"',
    ]) + '\r\n').encode('ascii'))

env = dict(os.environ, REAGENT_WEB_DATA_DIR=DATA, WEB_PORT='8778')
out = os.path.join(TMP, 'gitcheck.log')
with open(out, 'wb') as fh:
    subprocess.run(['cmd', '/c', script], env=env, stdout=fh, stderr=subprocess.STDOUT, timeout=300)
text = open(out, 'rb').read().decode('gbk', 'replace')
print('--- 输出 ---')
for line in text.strip().splitlines()[:12]:
    print('   ', line)

ok('git 可用（内置 2.56）', 'git version 2.56' in text)
ok('bash 可用', 'BASH_OK' in text)
ok('PATH 优先内置 git', os.path.join(ROOT, 'runtime', 'git', 'cmd', 'git.exe').lower() in text.lower())

subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'])
t = time.time()
while time.time() - t < 300 and os.path.exists(ROOT):
    time.sleep(2)
ok('卸载完成', not os.path.exists(ROOT))
shutil.rmtree(DATA, ignore_errors=True)
