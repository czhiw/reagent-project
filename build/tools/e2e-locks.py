import subprocess, os, time, shutil, glob

OLD = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.2.9-x64.exe'
NEW = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.3.0-x64.exe'
ROOT = r'C:\Users\admin\AppData\Local\Programs\Reagent'
DATA = r'D:\code\48reagent-for-window\build\tmp\locktest'
LOG = os.path.join(DATA, 'start.log')

def ok(label, cond):
    print(('PASS ' if cond else 'FAIL ') + label)

def procs():
    out = subprocess.run(['powershell', '-NoProfile', '-Command',
        "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like 'C:\\Users\\admin\\AppData\\Local\\Programs\\Reagent\\*' } | Select-Object -ExpandProperty ProcessId"],
        capture_output=True, text=True, errors='replace').stdout
    return [x.strip() for x in out.splitlines() if x.strip().isdigit()]

def start_services():
    os.makedirs(DATA, exist_ok=True)
    wrapper = os.path.join(DATA, 'run.cmd')
    with open(wrapper, 'w', encoding='ascii', newline='\r\n') as fh:
        fh.write('@echo off\r\n')
        fh.write('set "REAGENT_WEB_DATA_DIR=%s"\r\n' % DATA)
        fh.write('set "WEB_PORT=8786"\r\n')
        fh.write('call "%s\\bin\\server-start.cmd"\r\n' % ROOT)
    with open(os.path.join(DATA, 'out.log'), 'wb') as fh:
        subprocess.run(['cmd', '/c', wrapper], stdout=fh, stderr=subprocess.STDOUT, timeout=400)
    time.sleep(3)

# ---------- 1) 安装旧版并启动 ----------
shutil.rmtree(DATA, ignore_errors=True)
print('== 1. 安装 0.2.9 ==')
subprocess.run([OLD, '/S'])
ok('旧版安装成功', os.path.isfile(os.path.join(ROOT, 'runtime', 'node', 'node.exe')))

print('== 2. 启动服务（模拟用户正在使用）==')
start_services()
running = procs()
print('   运行中的进程:', running)
ok('旧版进程确实在运行', len(running) >= 2)

# ---------- 3) 直接覆盖安装新版（进程仍在运行）----------
print('== 3. 运行中直接覆盖安装 0.3.0（静默）==')
t = time.time()
r = subprocess.run([NEW, '/S'], timeout=1200)
print('   install exit', r.returncode, round(time.time() - t), 's')
ok('覆盖安装返回 0（无文件占用失败）', r.returncode == 0)
ok('新版文件已写入', os.path.isfile(os.path.join(ROOT, 'app', 'dist', 'server', 'index.js')))
left = procs()
print('   安装后残留进程:', left)
ok('旧进程已被清理', len(left) == 0)
ver = subprocess.run(['powershell', '-NoProfile', '-Command',
    "(Get-Item '%s\\Uninstall.exe').VersionInfo.FileVersion" % ROOT],
    capture_output=True, text=True, errors='replace').stdout.strip()
print('   安装后卸载器版本:', ver)

# ---------- 4) 运行中卸载 ----------
print('== 4. 启动后执行卸载 ==')
start_services()
ok('卸载前有运行中进程', len(procs()) >= 2)
subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'], timeout=600)
t = time.time()
while time.time() - t < 300 and os.path.exists(ROOT):
    time.sleep(2)
ok('运行中卸载也能清空目录', not os.path.exists(ROOT))
ok('卸载后无残留进程', len(procs()) == 0)

# ---------- 5) 清理后干净安装 ----------
print('== 5. 清理后重新安装 ==')
r = subprocess.run([NEW, '/S'], timeout=1200)
ok('重新安装成功', r.returncode == 0 and os.path.isfile(os.path.join(ROOT, 'runtime', 'git', 'cmd', 'git.exe')))
subprocess.run([os.path.join(ROOT, 'Uninstall.exe'), '/S'], timeout=600)
t = time.time()
while time.time() - t < 300 and os.path.exists(ROOT):
    time.sleep(2)
ok('最终卸载干净', not os.path.exists(ROOT))
shutil.rmtree(DATA, ignore_errors=True)
