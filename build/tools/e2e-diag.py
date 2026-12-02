import os, shutil, subprocess, time, ssl, urllib.request, json

EXE = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.2.2-x64.exe'
ROOT = r'C:\Users\admin\AppData\Local\Programs\Reagent'
DATA = r'C:\Users\admin\AppData\Local\Reagent'
TMP = r'D:\code\48reagent-for-window\build\tmp'
ctx = ssl.create_default_context(); ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE

def ok(label, cond):
    print(('PASS ' if cond else 'FAIL ') + label)

def run_quiet(args, timeout=400, env=None):
    out = os.path.join(TMP, 'run-out.log')
    with open(out, 'wb') as fh:
        p = subprocess.run(args, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout, env=env)
    return p.returncode, open(out, 'rb').read().decode('gbk', 'replace')

shutil.rmtree(DATA, ignore_errors=True)
print('install ...')
t = time.time()
r = subprocess.run([EXE, '/S'])
print('  exit', r.returncode, round(time.time()-t), 's')
ok('安装目录', os.path.isdir(ROOT))
ok('diagnose.cmd 已安装', os.path.isfile(os.path.join(ROOT, 'bin', 'diagnose.cmd')))
ok('start-background.cmd 已安装', os.path.isfile(os.path.join(ROOT, 'bin', 'start-background.cmd')))

# --- 场景 1：正常启动 ---
env = dict(os.environ, WEB_PORT='8796')
code, out = run_quiet(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-start.cmd')], env=env)
print('  server-start exit', code)
try:
    with urllib.request.urlopen('https://127.0.0.1:8796/api/healthz', context=ctx, timeout=6) as resp:
        healthy = resp.status == 200
except Exception:
    healthy = False
ok('正常启动 healthz=200', healthy)
run_quiet(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd')], env=env)
time.sleep(2)

# --- 场景 2：模拟 node.exe 被安全软件拦截（改名） ---
node = os.path.join(ROOT, 'runtime', 'node', 'node.exe')
node_bak = node + '.bak'
os.rename(node, node_bak)
try:
    code, out = run_quiet(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-start.cmd')], timeout=120, env=env)
    ok('拦截时给出明确错误（退出码非 0）', code != 0)
    ok('错误提示指向安全软件', '安全软件' in out or '无法执行' in out)
    print('  --- 提示内容 ---')
    for line in out.strip().splitlines()[:4]:
        print('   ', line)
finally:
    os.rename(node_bak, node)

# --- 场景 3：诊断脚本 ---
code, out = run_quiet(['cmd', '/c', os.path.join(ROOT, 'bin', 'diagnose.cmd')], timeout=600)
report = os.path.join(os.path.expanduser('~'), 'Desktop', 'Reagent-诊断报告.txt')
alt = r'D:\360MoveData\Users\admin\Desktop\Reagent-诊断报告.txt'
path = report if os.path.isfile(report) else (alt if os.path.isfile(alt) else None)
ok('诊断报告已生成', path is not None)
if path:
    text = open(path, encoding='utf-8', errors='replace').read()
    for kw in ['系统信息', '关键文件', '运行时能否执行', '端口占用', '服务日志 web.log', '安全软件']:
        ok('报告包含「%s」' % kw, kw in text)
    print('  报告大小', len(text), '字符')

# --- 卸载 ---
env = dict(os.environ, WEB_PORT='8796')
run_quiet(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd')], env=env)
time.sleep(2)
subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'])
t = time.time()
while time.time() - t < 300 and os.path.exists(ROOT):
    time.sleep(2)
ok('卸载完成', not os.path.exists(ROOT))
shutil.rmtree(DATA, ignore_errors=True)
