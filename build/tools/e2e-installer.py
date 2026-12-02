import subprocess, os, time, urllib.request, ssl, shutil

EXE = r'D:\code\48reagent-for-window\build\out\Reagent-Setup-0.1.0-x64.exe'
ROOT = r'C:\Users\admin\AppData\Local\Programs\Reagent'
DATA = r'C:\Users\admin\AppData\Local\Reagent'
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
BS = chr(92)

def run(*a, **kw):
    return subprocess.run(a, capture_output=True, text=True, encoding='utf-8', errors='replace', **kw)

def ok(label, cond):
    print(('PASS ' if cond else 'FAIL ') + label)
    return cond

def health(port):
    try:
        with urllib.request.urlopen(f'https://127.0.0.1:{port}/api/healthz', context=ctx, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False

def wait_gone(path, seconds=180):
    t = time.time()
    while time.time() - t < seconds:
        if not os.path.exists(path):
            return time.time() - t
        time.sleep(2)
    return None

shutil.rmtree(DATA, ignore_errors=True)
print('install ...')
t = time.time(); r = run(EXE, '/S'); print(f'  exit={r.returncode} {time.time()-t:.0f}s')

# 1) bundled pi + extension resolution
cmd = os.path.join(r'D:\code\48reagent-for-window\build\tmp', 'pi-e2e.cmd')
with open(cmd, 'w', encoding='ascii', newline='\r\n') as fh:
    fh.write('@echo off' + chr(13) + chr(10))
    fh.write('echo {} | "' + ROOT + BS + 'bin' + BS + 'pi.cmd" -c -e "' + ROOT + BS + 'app' + BS + 'extensions" --no-mcp --mode json --model reagent/x' + chr(13) + chr(10))
r = run('cmd', '/c', cmd)
out = (r.stdout + r.stderr).strip()
ok('bundled pi runs & loads extension', 'Failed to load extension' not in out)
print('   pi output:', out.splitlines()[0] if out else '(empty)')

# 2) one-click launch path (start.vbs) on a free port
env = dict(os.environ, WEB_PORT='8789')
r = run('wscript.exe', '//nologo', os.path.join(ROOT, 'bin', 'start.vbs'), env=env)
started = False
for _ in range(40):
    if health(8789):
        started = True; break
    time.sleep(1)
ok('start.vbs brings service up (port 8789)', started)
ok('default data dir initialised', os.path.isfile(os.path.join(DATA, 'data', 'web.db')))
run('cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd'), env=env)
time.sleep(2)
ok('service stopped', not health(8789))

# 3) silent uninstall, wait for real completion
print('uninstall ...')
t = time.time(); r = run(os.path.join(ROOT, 'Uninstall.exe'), '/S')
gone = wait_gone(ROOT)
ok(f'uninstall removed install dir (took {gone if gone else "> timeout"}s)', gone is not None)
ok('user data kept on silent uninstall', os.path.isdir(DATA))
print('   leftover in data:', os.listdir(DATA)[:5] if os.path.isdir(DATA) else None)
