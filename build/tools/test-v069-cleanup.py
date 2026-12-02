# -*- coding: utf-8 -*-
"""v0.6.9 清理逻辑隔离验收测试（不跑真实安装器、不碰真实数据/端口）。

运行：python build/tools/test-v069-cleanup.py

安全边界：
  * 所有文件都在 <repo>/build/tmp/ReagentTest69 之下（专用测试目录，非数据目录）；
  * 测试进程用 PING.EXE 冒充 bash.exe / node.exe，全部位于假安装目录内；
  * killall.cmd 的端口清理通过 REAGENT_KILL_PORTS 指向不存在的 59999，
    绝不 taskkill 本机 8787 / 8001 / 8799 上的开发实例；
  * 不调用 uninstaller、不写注册表、不设 REAGENT_WEB_DATA_DIR。
"""
import ctypes
import ctypes.wintypes as wt
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = r'D:\code\48reagent-for-window'
TEST = os.path.join(ROOT, r'build\tmp\ReagentTest69')
FAKE = os.path.join(TEST, 'fakedir')          # 假安装目录
TOOLS = os.path.join(ROOT, r'build\payload\bin')
STAGE_PY311 = os.path.join(ROOT, r'build\stage\runtime\py311')
HELPER = os.path.join(TOOLS, 'killbypath.py')
KILLALL = os.path.join(TOOLS, 'killall.cmd')
PY = os.path.join(FAKE, r'runtime\py311\python.exe')
PING = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'PING.EXE')
FAKE_PORT = '59999'

_psapi = ctypes.WinDLL('psapi', use_last_error=True)
_k32 = ctypes.WinDLL('kernel32', use_last_error=True)
_psapi.EnumProcesses.argtypes = [ctypes.POINTER(wt.DWORD), wt.DWORD, ctypes.POINTER(wt.DWORD)]
_k32.OpenProcess.restype = wt.HANDLE
_k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_k32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
_k32.CloseHandle.argtypes = [wt.HANDLE]
_k32.CreateFileW.restype = wt.HANDLE
_k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p,
                             wt.DWORD, wt.DWORD, wt.HANDLE]
_k32.WaitForSingleObject.restype = wt.DWORD
_k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
FILE_SHARE_DELETE = 0x00000004
OPEN_EXISTING = 3

results = []
procs = []


def all_pids():
    arr = (wt.DWORD * 8192)()
    used = wt.DWORD(0)
    if not _psapi.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(used)):
        return []
    return [arr[i] for i in range(used.value // ctypes.sizeof(wt.DWORD))]


def image_path(pid):
    h = _k32.OpenProcess(0x1000, False, pid)
    if not h or h == ctypes.c_void_p(-1).value:
        return None
    try:
        buf = ctypes.create_unicode_buffer(32768)
        size = wt.DWORD(32768)
        return buf.value if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else None
    finally:
        _k32.CloseHandle(h)


def processes_under(prefix):
    prefix = prefix.lower().rstrip('\\') + '\\'
    return {pid: p for pid, p in ((p, image_path(p)) for p in all_pids())
            if p and p.lower().startswith(prefix)}


def alive(pid):
    """判断进程是否还在：用 SYNCHRONIZE 权限打开并 WaitForSingleObject(h,0)。
    注意 OpenProcess(0x1000) 不含 SYNCHRONIZE，Wait 会返回 WAIT_FAILED，
    因此这里显式带 PROCESS_SYNCHRONIZE(0x00100000)。"""
    SYNC = 0x00100000
    h = _k32.OpenProcess(SYNC, False, pid)
    if not h or h == ctypes.c_void_p(-1).value:
        return False
    try:
        # WAIT_OBJECT_0(0) = 已终止；WAIT_TIMEOUT(258) = 仍在运行
        return _k32.WaitForSingleObject(h, 0) == 258
    finally:
        _k32.CloseHandle(h)


def listening_pids(ports):
    txt = subprocess.run(['netstat', '-ano', '-p', 'TCP'], capture_output=True,
                         text=True, errors='replace').stdout
    pids = set()
    for line in txt.splitlines():
        if 'LISTENING' not in line.upper():
            continue
        for port in ports:
            if re.search(r':%s\s' % port, line):
                m = re.search(r'(\d+)\s*$', line.strip())
                if m:
                    pids.add(int(m.group(1)))
    return pids


def run(args, env=None, timeout=180):
    e = dict(os.environ)
    if env:
        e.update(env)
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                       env=e, errors='replace')
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def spawn_ping(path):
    p = subprocess.Popen([path, '-t', '127.0.0.1'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=0x08000000)
    procs.append(p)
    return p


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def record(name, cond, detail=''):
    ok = bool(cond)
    results.append((name, ok))
    print(('  PASS  ' if ok else '  FAIL  ') + name + (('  | ' + detail) if detail else ''))
    return ok


def cleanup_test_tree():
    if os.path.basename(TEST) != 'ReagentTest69' or not os.path.isabs(TEST):
        raise SystemExit('refuse to clean unexpected path: ' + TEST)
    for _ in range(4):
        try:
            shutil.rmtree(TEST)
            break
        except OSError:
            time.sleep(0.5)
    # 不留半截目录
    if os.path.isdir(TEST):
        print('[warn] test tree still exists: ' + TEST)


def reap_all():
    for p in procs:
        try:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=3)
        except Exception:
            pass


def main():
    # ---------------- 安全前置 ----------------
    live = os.environ.get('REAGENT_WEB_DATA_DIR', '')
    print('[guard] REAGENT_WEB_DATA_DIR = %r' % live)
    print('[guard] test tree           = %r' % TEST)
    if live and os.path.normcase(os.path.abspath(TEST)) == os.path.normcase(os.path.abspath(live)):
        raise SystemExit('ABORT: test path equals live data dir')

    host_pids = listening_pids(['8787', '8001', '8799'])
    print('[guard] host listeners on 8787/8001/8799: %s' % sorted(host_pids))
    outsiders = {}
    for pid in all_pids():
        p = image_path(pid)
        if p and os.path.basename(p).lower() in ('node.exe', 'bash.exe', 'python.exe', 'pythonw.exe'):
            outsiders[pid] = p
    print('[guard] existing node/bash/python processes: %d' % len(outsiders))
    for pid, p in list(outsiders.items())[:12]:
        print('         %5d %s' % (pid, p))

    # ---------------- 搭建假安装目录 ----------------
    cleanup_test_tree()
    os.makedirs(os.path.join(FAKE, r'runtime\git\usr\bin'), exist_ok=True)
    os.makedirs(os.path.join(FAKE, r'runtime\node'), exist_ok=True)
    os.makedirs(os.path.join(FAKE, 'bin'), exist_ok=True)
    shutil.copytree(STAGE_PY311, os.path.join(FAKE, r'runtime\py311'))
    shutil.copy2(PING, os.path.join(FAKE, r'runtime\git\usr\bin\bash.exe'))
    shutil.copy2(PING, os.path.join(FAKE, r'runtime\node\node.exe'))
    shutil.copy2(HELPER, os.path.join(FAKE, r'bin\killbypath.py'))
    shutil.copy2(KILLALL, os.path.join(FAKE, r'bin\killall.cmd'))
    with open(os.path.join(FAKE, r'runtime\node\keep.txt'), 'w') as f:
        f.write('untouched')
    # 放在 py311 下的假 dll，用来验证 --unlock 会跳过 helper 自身运行目录
    with open(os.path.join(FAKE, r'runtime\py311\dummy_test.dll'), 'wb') as f:
        f.write(b'MZ' + b'\x00' * 512)

    fake_bash = os.path.join(FAKE, r'runtime\git\usr\bin\bash.exe')
    fake_node = os.path.join(FAKE, r'runtime\node\node.exe')
    bash_hash = sha(fake_bash)

    try:
        # ---------------- S1: --kill 独立运行 ----------------
        print('\n=== S1: --kill 独立运行（完全不经过 PowerShell）===')
        pb = spawn_ping(fake_bash)
        pn = spawn_ping(fake_node)
        time.sleep(0.8)
        before = processes_under(FAKE)
        record('S1 两个测试进程确实在假目录内运行',
               pb.pid in before and pn.pid in before,
               'found=%s' % sorted(before.keys()))
        rc, out = run([PY, HELPER, FAKE, '--kill'])
        time.sleep(0.6)
        record('S1 --kill 退出码为 0', rc == 0, 'rc=%d' % rc)
        record('S1 --kill 输出包含 KILL 记录', 'KILL ' in out, out.strip()[:300])
        record('S1 目录内进程被全部结束',
               not alive(pb.pid) and not alive(pn.pid) and not processes_under(FAKE),
               'under=%s' % processes_under(FAKE))
        lost = [pid for pid in outsiders if not alive(pid)]
        record('S1 宿主 8787/8001/8799 监听进程未被误杀',
               all(alive(pid) for pid in host_pids),
               'hosts=%s lost_outsiders=%s' % (sorted(host_pids), lost))

        # ---------------- S2: --unlock 改名 + 可写入新文件 ----------------
        print('\n=== S2: --unlock 改名 + 新文件可写入（杀不掉的兜底）===')
        # 从「目录外」的测试进程持有句柄：desired=GENERIC_READ, share=READ|DELETE
        # -> 别人再想 GENERIC_WRITE 会拿到 ERROR_SHARING_VIOLATION(32)
        # -> 但 FILE_SHARE_DELETE 允许改名，正好模拟「运行中的镜像可改名」
        h = _k32.CreateFileW(fake_bash, GENERIC_READ,
                             FILE_SHARE_READ | FILE_SHARE_DELETE, None,
                             OPEN_EXISTING, 0, None)
        locked_handle = bool(h) and h != ctypes.c_void_p(-1).value
        record('S2 已从目录外句柄锁住 bash.exe', locked_handle,
               'handle=%s lastErr=%d' % (h, ctypes.get_last_error()))
        rc, out = run([PY, HELPER, FAKE, '--unlock'])
        record('S2 --unlock 退出码为 0', rc == 0, 'rc=%d' % rc)
        renamed = fake_bash + '.reagent-old'
        record('S2 被占用文件被改名成 *.reagent-old',
               os.path.isfile(renamed) and not os.path.exists(fake_bash),
               out.strip()[:300])
        record('S2 改名保留原内容',
               os.path.isfile(renamed) and sha(renamed) == bash_hash)
        record('S2 未被占用的 node.exe 没有被误改名',
               os.path.isfile(fake_node) and not os.path.exists(fake_node + '.reagent-old'))
        record('S2 普通文件 keep.txt 未受影响',
               os.path.isfile(os.path.join(FAKE, r'runtime\node\keep.txt')))
        try:
            with open(fake_bash, 'wb') as f:
                f.write(b'NEW-BASH-FROM-INSTALLER')
            writable = True
        except OSError as ex:
            writable = False
            print('         write error: %s' % ex)
        record('S2 原路径可写入新 bash.exe（安装不再 Abort）', writable,
               'content=%r' % (open(fake_bash, 'rb').read()[:24] if writable else None))
        if locked_handle:
            _k32.CloseHandle(h)

        # ---------------- S3: --cleanup ----------------
        print('\n=== S3: --cleanup 清掉上一轮遗留 ===')
        rc, out = run([PY, HELPER, FAKE, '--cleanup'])
        record('S3 --cleanup 退出码为 0', rc == 0, 'rc=%d' % rc)
        record('S3 输出报告 CLEANED 1', 'CLEANED 1' in out, out.strip()[:200])
        record('S3 *.reagent-old 已删除', not os.path.exists(renamed))
        record('S3 新写入的 bash.exe 未被误删', os.path.isfile(fake_bash))

        # ---------------- S4: --unlock 跳过 helper 自身 py311 ----------------
        print('\n=== S4: --unlock 跳过 helper 自身 py311 目录 ===')
        # 让 py311 下的假 dll 处于「被占用」状态，若跳过逻辑失效就会被改名
        h4 = _k32.CreateFileW(os.path.join(FAKE, r'runtime\py311\dummy_test.dll'),
                              GENERIC_WRITE, FILE_SHARE_READ, None, OPEN_EXISTING, 0, None)
        rc, out = run([PY, HELPER, FAKE, '--unlock'])
        py311 = os.path.join(FAKE, r'runtime\py311')
        olds = [p for p in _walk(py311) if p.endswith('.reagent-old')]
        record('S4 --unlock 退出码为 0', rc == 0, 'rc=%d  out=%s' % (rc, out.strip()[:200]))
        record('S4 py311 下 0 个残留改名', len(olds) == 0, 'count=%d' % len(olds))
        record('S4 py311 的 python.exe 仍在原位', os.path.isfile(os.path.join(py311, 'python.exe')))
        if h4 and h4 != ctypes.c_void_p(-1).value:
            _k32.CloseHandle(h4)

        # ---------------- S5: killall.cmd 全流程 ----------------
        print('\n=== S5: killall.cmd 全流程（假端口 + 假服务脚本）===')
        shutil.copy2(PING, fake_bash)      # 还原成可执行（S2 写成了文本）
        for s in ('server-stop.cmd', 'codebuddy-stop.cmd'):
            with open(os.path.join(FAKE, 'bin', s), 'w') as f:
                f.write('@echo off\r\nexit /b 0\r\n')
        pb2 = spawn_ping(fake_bash)
        pn2 = spawn_ping(fake_node)
        time.sleep(0.8)
        record('S5 测试进程已启动', alive(pb2.pid) and alive(pn2.pid))
        env = {
            'REAGENT_KILL_PORTS': FAKE_PORT,
            'REAGENT_KILL_GUARD_PID': str(os.getpid()),
        }
        rc, out = run(['cmd', '/c', KILLALL, FAKE, TOOLS], env=env)
        time.sleep(0.6)
        record('S5 killall.cmd 退出码为 0', rc == 0, 'rc=%d' % rc)
        record('S5 三轮清理都执行了', out.count('[killall] round') >= 3,
               'rounds=%d' % out.count('[killall] round'))
        record('S5 ctypes --kill 与 --unlock 均被调用',
               'KILLED' in out and 'RENAMED' in out,
               out.strip()[:900])
        record('S5 目录内进程被清理干净',
               not alive(pb2.pid) and not alive(pn2.pid) and not processes_under(FAKE),
               'under=%s' % processes_under(FAKE))
        record('S5 宿主监听进程未被误杀', all(alive(pid) for pid in host_pids),
               'hosts=%s' % sorted(host_pids))
        still = listening_pids(['8787', '8001', '8799'])
        record('S5 8787/8001/8799 监听仍在', host_pids.issubset(still),
               'before=%s after=%s' % (sorted(host_pids), sorted(still)))
        record('S5 最终报告 ports free', 'done, ports free' in out, out.strip()[-400:])

        # ---------------- S6: 编码 / 跨 Python 版本 / 缺目录 ----------------
        print('\n=== S6: 编码、跨 Python 版本、目标目录不存在 ===')
        raw = open(KILLALL, 'rb').read()
        record('S6 killall.cmd 为 CRLF（无孤立 LF）',
               b'\r\n' in raw and raw.count(b'\n') == raw.count(b'\r\n'))
        record('S6 killall.cmd 可按 GBK 解码', _gbk_ok(raw))
        rc, out = run([sys.executable, HELPER, FAKE, '--kill'])
        record('S6 非内置 Python (%s) 也能跑 --kill' % sys.version.split()[0],
               rc == 0 and 'KILLED' in out, out.strip()[:200])
        missing = os.path.join(TEST, 'ReagentTest69Missing')
        rc, out = run(['cmd', '/c', KILLALL, missing, TOOLS], env=env)
        # 目录不存在时 PY 为空 -> helper 不被调用，故不应要求 TARGET-MISSING；
        # 期望：不崩溃、不误杀、正常收尾
        record('S6 目标目录不存在时 killall.cmd 正常退出（rc=0 / ports free）',
               rc == 0 and 'done, ports free' in out,
               'rc=%d out=%s' % (rc, out.strip()[-400:]))
        rc2, out2 = run([PY, HELPER, missing, '--kill'])
        record('S6 helper 直接面对不存在的目录也返回 TARGET-MISSING',
               rc2 == 0 and 'TARGET-MISSING' in out2, out2.strip()[:200])

        # ---------------- S7: 无内置 Python 时的镜像名兜底（mock，不真杀） ----------------
        print('\n=== S7: 无内置 Python 分支（mock taskkill，验证不误杀）===')
        naked = os.path.join(TEST, 'ReagentTest69NoPy')
        os.makedirs(os.path.join(naked, r'runtime\git\usr\bin'), exist_ok=True)
        os.makedirs(os.path.join(naked, r'runtime\node'), exist_ok=True)
        shutil.copy2(PING, os.path.join(naked, r'runtime\git\usr\bin\bash.exe'))
        shutil.copy2(PING, os.path.join(naked, r'runtime\node\node.exe'))
        mockdir = os.path.join(TEST, 'mockbin')
        os.makedirs(mockdir, exist_ok=True)
        mock = os.path.join(mockdir, 'taskkill.cmd')
        with open(mock, 'w') as f:
            f.write('@echo off\r\n>> "%s\\mock-taskkill.log" echo %%*\r\nexit /b 0\r\n'
                    % TEST.replace('\\', '\\\\'))
        env7 = dict(env)
        env7['PATH'] = mockdir + ';' + os.environ.get('PATH', '')
        rc7, out7 = run(['cmd', '/c', KILLALL, naked, TOOLS], env=env7)
        log = os.path.join(TEST, 'mock-taskkill.log')
        calls = open(log, encoding='utf-8', errors='replace').read() if os.path.isfile(log) else ''
        record('S7 mock taskkill 分支退出码为 0', rc7 == 0, 'rc=%d' % rc7)
        record('S7 无 Python 时才走镜像名兜底（记录了 /IM bash.exe 等）',
               '/IM bash.exe' in calls and '/IM node.exe' in calls,
               'calls=%r' % calls.strip()[:300])
        record('S7 宿主监听进程仍存活（mock 未真杀）',
               all(alive(pid) for pid in host_pids),
               'hosts=%s' % sorted(host_pids))
        # 关键：有内置 Python 的正常路径不得出现任何按镜像名 taskkill
        # （S5 用的是真实 taskkill，这里单独用 mock 再跑一次 FAKE）
        log2 = os.path.join(TEST, 'mock-taskkill2.log')
        with open(mock, 'w') as f:
            f.write('@echo off\r\n>> "%s" echo %%*\r\nexit /b 0\r\n' % log2.replace('\\', '\\\\'))
        env7['REAGENT_KILL_PORTS'] = FAKE_PORT
        run(['cmd', '/c', KILLALL, FAKE, TOOLS], env=env7)
        calls2 = open(log2, encoding='utf-8', errors='replace').read() if os.path.isfile(log2) else ''
        record('S7 有内置 Python 的正常路径不触发按镜像名 taskkill',
               '/IM bash.exe' not in calls2 and '/IM node.exe' not in calls2,
               'calls2=%r' % calls2.strip()[:300])

        # ---------------- S8: 禁用 PowerShell 轮次，单独验证 ctypes 路径 ----------------
        print('\n=== S8: killall.cmd 在 PowerShell 不可用时的纯 ctypes 路径 ===')
        shutil.copy2(PING, fake_bash)
        pb8 = spawn_ping(fake_bash)
        pn8 = spawn_ping(fake_node)
        time.sleep(0.8)
        record('S8 测试进程已启动', alive(pb8.pid) and alive(pn8.pid))
        env8 = dict(env)
        env8['SystemRoot'] = os.path.join(TEST, 'ReagentTest69NoSystemRoot')  # PSX 路径失效
        rc8, out8 = run(['cmd', '/c', KILLALL, FAKE, TOOLS], env=env8)
        time.sleep(0.6)
        record('S8 退出码为 0', rc8 == 0, 'rc=%d' % rc8)
        record('S8 ctypes --kill 报出 KILLED 2', 'KILLED 2' in out8,
               out8.strip()[:900])
        record('S8 目录内进程被纯 ctypes 路径清理干净',
               not alive(pb8.pid) and not alive(pn8.pid) and not processes_under(FAKE),
               'under=%s' % processes_under(FAKE))
        record('S8 宿主监听进程仍存活', all(alive(pid) for pid in host_pids),
               'hosts=%s' % sorted(host_pids))

    finally:
        reap_all()

    total = len(results)
    passed = sum(1 for _, ok in results if ok)
    print('\n==================== RESULT ====================')
    print('  %d / %d passed' % (passed, total))
    failed = [n for n, ok in results if not ok]
    if failed:
        print('  FAILED:')
        for n in failed:
            print('    - ' + n)
    print('================================================')
    cleanup_test_tree()
    print('[cleanup] removed %s' % TEST)
    return 0 if passed == total else 1


def _walk(root):
    for base, dirs, files in os.walk(root):
        for n in files:
            yield os.path.join(base, n)


def _gbk_ok(raw):
    try:
        raw.decode('gbk')
        return True
    except Exception:
        return False


if __name__ == '__main__':
    sys.exit(main())
