"""修复「宿主指向了测试数据目录」：停机 → 还原数据目录指向 → 补回模型 → 启服务。

背景（2026-11-09 第二次自伤）：
  1. v0.6.6 安装器把 HKCU\\Environment\\REAGENT_WEB_DATA_DIR 写成 `D:\\ReagentTestData66`；
  2. 卸载器的 killall 在「还原环境变量」那一步之前就把 E2E 编排进程打死了
     （build/tmp/e2e066.log 停在 `--- 3) silent uninstall ---`），于是没还原；
  3. 卸载器删掉了该注册表值，但 Explorer 里还留着安装时广播的旧值 `D:\\ReagentTestData66`；
  4. 18:28:41 从 Explorer 启动的宿主继承了旧值 → 界面显示空工作台（真实数据没被删）。

为什么必须挂计划任务：停服务会 taskkill /T 掉宿主进程树，本 agent 也在其中。
"""
import json
import os
import shutil
import sqlite3
import ssl
import subprocess
import sys
import time
import urllib.request

ROOT = r'C:\reagent'
DATA = r'D:\ReagentData66'
TEST_DATA = r'D:\ReagentTestData66'
SRC_DB = r'C:\reagent\data\web.db'          # 事故前的旧库（含原始 4 个模型配置）
BACKUP = r'D:\Backup-reagent-20261109'
LOG = os.path.join(BACKUP, 'fix-datadir.log')
MERGE_SRC = r'D:\code\48reagent-for-window\build\tools\fix-datadir-merge.py'
PORT = 8787
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def log(msg):
    os.makedirs(BACKUP, exist_ok=True)
    line = f'[{time.strftime("%H:%M:%S")}] {msg}'
    with open(LOG, 'a', encoding='utf-8') as fh:
        fh.write(line + '\n')
    print(line, flush=True)


def healthy():
    try:
        with urllib.request.urlopen(f'https://127.0.0.1:{PORT}/api/healthz',
                                    context=CTX, timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def counts(db=None):
    db = db or os.path.join(DATA, 'web.db')
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    try:
        return {t: con.execute(f'select count(*) from {t}').fetchone()[0]
                for t in ('projects', 'sessions', 'turns', 'session_attachments', 'model')}
    finally:
        con.close()


def env_value():
    r = subprocess.run(['reg', 'query', r'HKCU\Environment', '/v', 'REAGENT_WEB_DATA_DIR'],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0:
        return None
    for line in (r.stdout or '').splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0].upper() == 'REAGENT_WEB_DATA_DIR':
            return ' '.join(parts[2:])
    return None


def set_hkcu_env(value):
    r = subprocess.run(['reg', 'add', r'HKCU\Environment', '/v', 'REAGENT_WEB_DATA_DIR',
                        '/t', 'REG_EXPAND_SZ', '/d', value, '/f'],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    log(f'  写回 HKCU 环境变量 -> {value}（exit={r.returncode}）现在={env_value()!r}')
    # 广播 WM_SETTINGCHANGE，让 Explorer 也刷新（否则又会被旧值覆盖）
    try:
        subprocess.run(['powershell', '-NoProfile', '-Command',
                        'Add-Type -Namespace W -Name N -MemberDefinition '
                        '"[DllImport(\"user32.dll\", SetLastError=true, CharSet=CharSet.Auto)]'
                        'public static extern IntPtr SendMessageTimeout(IntPtr hWnd, uint Msg, '
                        'UIntPtr wParam, string lParam, uint fuFlags, uint uTimeout, out UIntPtr lpdwResult);";'
                        '$r=[UIntPtr]::Zero; [void][W.SendMessage]::SendMessageTimeout('
                        '[IntPtr]0xffff, 0x1A, [UIntPtr]::Zero, "Environment", 2, 3000, [ref]$r)'],
                       capture_output=True, text=True, timeout=30)
        log('  已广播 WM_SETTINGCHANGE')
    except Exception as exc:
        log(f'  ! 广播失败（不影响服务本身）: {exc!r}')


def main():
    delay = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    if delay:
        log(f'等待 {delay}s 让 agent 把答复发出去 ...')
        time.sleep(delay)

    node = shutil.which('node') or r'D:\本地使用工具\NodeJS\node.exe'
    log('=' * 60)
    log(f'== 开始修复：目标数据目录 {DATA}，node={node}')
    if not os.path.isdir(DATA):
        log('!! 目标数据目录不存在，中止（不启动服务，避免建空库）')
        return

    # 0) 记录现状
    log('当前 HKCU 指向: %r' % (env_value(),))
    try:
        log('当前宿主的 env（若可读）: %r' % (
            subprocess.run(['powershell', '-NoProfile', '-Command',
                            "(Get-CimInstance Win32_Process -Filter \"ProcessId=$PID\" ) ; "
                            "'skip'"], capture_output=True, text=True).stdout.strip()[:40],))
    except Exception:
        pass
    log('修复前真实库统计: ' + str(counts()))

    # 1) 停服务（会杀掉本 agent 的父进程树，本脚本在计划任务里独立运行）
    log('停服务 ...')
    r = subprocess.run([node, 'launcher.mjs', 'stop'], cwd=ROOT,
                       capture_output=True, text=True, timeout=300)
    log(f'  stop exit={r.returncode} {(r.stdout or "").strip()[:200]}')
    for _ in range(60):
        if not healthy():
            break
        time.sleep(1)
    log('  服务已停' if not healthy() else '  ! 服务仍在响应')
    time.sleep(2)

    # 2) 备份当前真实库
    ts = time.strftime('%Y%m%d-%H%M%S')
    if os.path.isfile(os.path.join(DATA, 'web.db')):
        dst = os.path.join(BACKUP, f'web.db.before-datadir-fix-{ts}')
        shutil.copy2(os.path.join(DATA, 'web.db'), dst)
        log(f'  已备份真实库 -> {dst}')

    # 3) 还原数据目录指向
    set_hkcu_env(DATA)

    # 4) 补回丢失的模型配置（事故前的旧库里有 4 个，现在真实库里只剩 1 个自带的）
    if os.path.isfile(MERGE_SRC):
        log('补回模型配置 ...')
        r = subprocess.run([sys.executable, MERGE_SRC], capture_output=True, text=True,
                           encoding='utf-8', errors='replace', timeout=300)
        for line in (r.stdout or '').strip().splitlines():
            log('  | ' + line)
        if (r.stderr or '').strip():
            log('  ! stderr: ' + (r.stderr or '').strip()[:400])
    else:
        log(f'  ! 缺少 {MERGE_SRC}，跳过模型补齐')

    log('修复后库统计: ' + str(counts()))

    # 5) 用正确环境启动服务（不依赖 Explorer 的脏环境）
    log('启动服务（REAGENT_WEB_DATA_DIR=%s）...' % DATA)
    env = dict(os.environ)
    env['REAGENT_WEB_DATA_DIR'] = DATA
    env['WEB_PORT'] = str(PORT)
    r = subprocess.run([node, 'launcher.mjs', 'start'], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=600)
    log(f'  start exit={r.returncode} {(r.stdout or "").strip()[-300:]} {(r.stderr or "").strip()[-300:]}')
    ok = False
    for _ in range(120):
        if healthy():
            ok = True
            break
        time.sleep(1)
    log('服务已恢复（healthz 200）' if ok else '!! 服务未起来，请手动 C:\\reagent\\start.cmd')
    log('最终库统计: ' + str(counts()))
    log('== 结束')
    # 测试目录只读保留，供人工核对本次会话；不要自动删（避免又踩红线）
    if os.path.isdir(TEST_DATA):
        log(f'提示：{TEST_DATA} 未删除（里面是今天 18:30 这次会话），确认无用后再手工清理')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        log(f'!! 异常: {exc!r}')
        try:
            node = shutil.which('node')
            env = dict(os.environ, REAGENT_WEB_DATA_DIR=DATA, WEB_PORT=str(PORT))
            subprocess.run([node, 'launcher.mjs', 'start'], cwd=ROOT, env=env, timeout=600,
                           capture_output=True, text=True)
            log('已尝试重启服务')
        except Exception as exc2:
            log(f'!! 重启也失败: {exc2!r}（请手动运行 C:\\reagent\\start.cmd）')
