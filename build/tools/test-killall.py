"""实测 killall.cmd（安全版：保护自身进程树，不使用 8787/8001/8799）"""
import os, shutil, subprocess, time

BUILD = r'D:\code\48reagent-for-window\build'
work = os.path.join(BUILD, 'tmp', 'fakeinst')
TEST_PORT = 18787

def parents(pid, limit=10):
    chain, cur = [], pid
    for _ in range(limit):
        r = subprocess.run(['powershell','-NoProfile','-Command',
             "(Get-CimInstance Win32_Process -Filter 'ProcessId=%d').ParentProcessId" % cur],
             capture_output=True, text=True, encoding='gbk', errors='replace')
        try: nxt = int((r.stdout or '').strip() or 0)
        except ValueError: break
        if not nxt or nxt == cur: break
        chain.append(nxt); cur = nxt
    return chain

guard = parents(os.getpid())
print('保护名单 PID:', guard)

shutil.rmtree(work, ignore_errors=True)
os.makedirs(os.path.join(work, 'bin'))
shutil.copy(os.path.join(BUILD,'payload','bin','killall.cmd'), os.path.join(work,'bin','killall.cmd'))
shutil.copytree(os.path.join(BUILD,'tools','py311'), os.path.join(work,'runtime','py311'))

node = subprocess.Popen([os.path.join(BUILD,'stage','runtime','node','node.exe'),'-e',
    'require("http").createServer((q,s)=>s.end("x")).listen(%d,"127.0.0.1")' % TEST_PORT])
py = subprocess.Popen([os.path.join(work,'runtime','py311','python.exe'),'-c','import time; time.sleep(120)'])
time.sleep(3)
print('启动前: 端口 node alive =', node.poll() is None, '| 目录内 python alive =', py.poll() is None)

env = dict(os.environ,
           REAGENT_KILL_GUARD_PID=str(os.getpid()),
           REAGENT_KILL_PORTS=str(TEST_PORT))
r = subprocess.run(['cmd','/c', os.path.join(work,'bin','killall.cmd'), work],
                   capture_output=True, text=True, encoding='gbk', errors='replace', env=env)
print('---- killall 输出 ----')
print((r.stdout or '').strip()[:1200])

time.sleep(2)
print('清理后: 端口 node alive =', node.poll() is None, '(期望 False)')
print('清理后: 目录内 python alive =', py.poll() is None, '(期望 False)')
print('本进程仍在运行 = True (能走到这行说明没自杀)')
for p in (node, py):
    if p.poll() is None: p.kill()
shutil.rmtree(work, ignore_errors=True)
