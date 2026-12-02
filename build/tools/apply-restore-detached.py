"""停机迁移：停服务 → 把旧会话并回 web.db → 启服务 → 校验。

为什么必须停机：产品用 sql.js（内存库），只在写入时把整库刷到 web.db。<pid>.tmp，
运行中直接改磁盘上的 web.db 会被下一次刷盘覆盖。本脚本由计划任务（脱离 agent
进程树）启动，因此即使执行 taskkill /T 杀掉服务树（含 agent 自身）也能继续跑完。

用法（由 apply-restore.cmd 或 schtasks 调用，参数为等待秒数）：
    pythonw apply-restore-detached.py 25
"""
import os
import shutil
import sqlite3
import ssl
import subprocess
import sys
import time
import urllib.request

ROOT = r'C:\reagent'
DATA = os.environ.get('REAGENT_WEB_DATA_DIR') or r'D:\ReagentData66'
WORK = r'D:\code\48reagent-for-window'
MERGE = os.path.join(WORK, 'build', 'tools', 'restore-old-sessions.py')
LOG = r'D:\Backup-reagent-20261109\restore.log'
PORT = 8787
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def log(msg):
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


def counts():
    con = sqlite3.connect(f'file:{os.path.join(DATA, "web.db")}?mode=ro', uri=True)
    try:
        return {t: con.execute(f'select count(*) from {t}').fetchone()[0]
                for t in ('projects', 'sessions', 'turns', 'session_attachments')}
    finally:
        con.close()


def main():
    delay = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    if delay:
        log(f'等待 {delay}s 让 agent 先把答复发出去 ...')
        time.sleep(delay)

    node = shutil.which('node') or r'D:\本地使用工具\NodeJS\node.exe'
    log(f'== 开始：data={DATA} node={node}')
    log('迁移前库内统计：' + str(counts()))

    # 1) 停服务（会 taskkill /T 掉本 agent 进程树，本脚本独立于该树）
    log('停服务 ...')
    r = subprocess.run([node, 'launcher.mjs', 'stop'], cwd=ROOT,
                       capture_output=True, text=True, timeout=300)
    log(f'  stop exit={r.returncode} {(r.stdout or "").strip()[:200]} {(r.stderr or "").strip()[:200]}')
    for _ in range(60):
        if not healthy():
            break
        time.sleep(1)
    log('  服务已停' if not healthy() else '  ! 服务仍在响应，继续尝试迁移')

    # 2) 迁移（幂等：已存在的项目目录跳过，行用 INSERT OR IGNORE）
    log('执行合并 ...')
    r = subprocess.run([sys.executable, MERGE], cwd=WORK,
                       capture_output=True, text=True, timeout=600)
    for line in (r.stdout or '').strip().splitlines()[-25:]:
        log('  | ' + line)
    if r.stderr.strip():
        log('  ! stderr: ' + r.stderr.strip()[:500])
    log('合并后库内统计：' + str(counts()))

    # 3) 启服务
    log('启动服务 ...')
    r = subprocess.run([node, 'launcher.mjs', 'start'], cwd=ROOT,
                       capture_output=True, text=True, timeout=600)
    log(f'  start exit={r.returncode} {(r.stdout or "").strip()[-300:]} {(r.stderr or "").strip()[-300:]}')
    ok = False
    for _ in range(120):
        if healthy():
            ok = True
            break
        time.sleep(1)
    log('服务已恢复（healthz 200）' if ok else '! 服务未起来，请手动 C:\\reagent\\start.cmd')
    log('最终库内统计：' + str(counts()))
    log('== 结束')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:  # 任何异常都要尽力把服务拉起来
        log(f'!! 异常: {exc!r}')
        try:
            node = shutil.which('node')
            subprocess.run([node, 'launcher.mjs', 'start'], cwd=ROOT, timeout=600,
                           capture_output=True, text=True)
            log('已尝试重启服务')
        except Exception as exc2:
            log(f'!! 重启也失败: {exc2!r}（请手动运行 C:\\reagent\\start.cmd）')
