"""把 C:\\reagent 实例真正恢复到「原会话 + 原模型配置」可见的状态（停机执行）。

本次事故的真实剩余问题（2026-11-09 20:45 查明）：
  1. 宿主 8787 仍是 18:28 启动的旧进程，环境里 `REAGENT_WEB_DATA_DIR=D:\\ReagentTestData66`
     （launcher stop 因 web.pid 丢失而认为「没在运行」，所以一直没被换掉）；
  2. 真实库里 5 个项目中有 4 个、还有 4 个附件，`owner_id` 还是**旧库用户**
     `51e0a4e9…`，而新库唯一的 admin 是 `25a1b05d…`；
     服务端查询是 `owner_id = <当前登录用户>` → 数据在库里但界面上一片空；
  3. 今天 18:30 这次会话只存在于测试数据目录 D:\\ReagentTestData66。

做什么（顺序）：
  备份库 → 杀掉 8787 上的旧宿主 → 修正 owner_id → 把 18:30 会话并入真实库 →
  用干净环境启动 → healthz / API 校验。

在计划任务里跑，因为杀宿主会连带杀掉本 agent 的进程树。
"""
import json
import os
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import time
import urllib.request

ROOT = r'C:\reagent'
DATA = r'D:\ReagentData66'
TEST_DATA = r'D:\ReagentTestData66'
BACKUP = r'D:\Backup-reagent-20261109'
LOG = os.path.join(BACKUP, 'restore-all.log')
PORT = 8787
OLD_USER = '51e0a4e90ae149ae9877c446cec18675'
NEW_USER = '25a1b05df5574a7e94bb9fc7163b2e66'
REAL_MODEL = '2b165113da8e431fb6e6448090f0328c'      # 真实库现有的 deepseek-flash
SESSION_IN = (r'16440fae16ef4bafb69b3897deb7893d',
              r'6829ce4a196d458c93a0b5024488ac68')   # 测试目录里 18:30 的这次会话
SESSION_INTO_PROJECT = '10aa4320d70c47a7be4113093c81c00c'  # 并入同一 workspace 的现有项目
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
        with urllib.request.urlopen(f'https://127.0.0.1:{PORT}/api/healthz', context=CTX, timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def port_busy():
    s = socket.socket()
    s.settimeout(1)
    try:
        return s.connect_ex(('127.0.0.1', PORT)) == 0
    finally:
        s.close()


def stats(db=None):
    con = sqlite3.connect(f'file:{db or os.path.join(DATA, "web.db")}?mode=ro', uri=True)
    try:
        out = {t: con.execute(f'select count(*) from {t}').fetchone()[0]
               for t in ('projects', 'sessions', 'turns', 'session_attachments', 'model')}
        out['orphan_projects'] = con.execute(
            'select count(*) from projects where owner_id not in (select id from users)').fetchone()[0]
        return out
    finally:
        con.close()


def kill_host():
    """按端口找宿主的 node 进程并杀掉整棵进程树（只杀 dist\\server\\index.js）。"""
    ps = ('Get-NetTCPConnection -LocalPort %d -State Listen -ErrorAction SilentlyContinue | '
          'Select-Object -ExpandProperty OwningProcess -Unique' % PORT)
    r = subprocess.run(['powershell', '-NoProfile', '-Command', ps],
                       capture_output=True, text=True, timeout=60)
    pids = [p.strip() for p in (r.stdout or '').split() if p.strip().isdigit()]
    if not pids:
        log('  8787 上没有监听进程')
        return
    for pid in pids:
        q = subprocess.run(['powershell', '-NoProfile', '-Command',
                            f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine"],
                           capture_output=True, text=True, timeout=60)
        cmd = (q.stdout or '').strip()
        log(f'  8787 -> PID {pid}: {cmd[:120]}')
        if 'dist\\server\\index.js' not in cmd and 'dist/server/index.js' not in cmd:
            log(f'  ! PID {pid} 不是 reagent 服务，跳过（避免误杀）')
            continue
        k = subprocess.run(['taskkill', '/F', '/T', '/PID', pid],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
        log(f'  taskkill {pid}: exit={k.returncode} {(k.stdout or "").strip()[:120]}')


def fix_owner(con):
    """把旧库用户的 owner_id 统一改成当前唯一 admin。"""
    tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
    total = 0
    for t in tables:
        cols = [r[1] for r in con.execute(f'PRAGMA table_info("{t}")')]
        if 'owner_id' not in cols:
            continue
        n = con.execute(f'select count(*) from "{t}" where owner_id=?', (OLD_USER,)).fetchone()[0]
        if n:
            con.execute(f'update "{t}" set owner_id=? where owner_id=?', (NEW_USER, OLD_USER))
            log(f'  {t}: {n} 行 owner_id 改为当前 admin')
            total += n
    if not total:
        log('  没有需要改 owner_id 的行')


def merge_today_session(con):
    """把测试数据目录里 18:30 这次会话并进真实库（行 + 磁盘目录）。"""
    src_pid, src_sid = SESSION_IN
    src_db = os.path.join(TEST_DATA, 'web.db')
    proj_row = None
    if not os.path.isfile(src_db):
        log('  测试目录库不存在，跳过会话合并')
        return
    s = sqlite3.connect(f'file:{src_db}?mode=ro', uri=True)
    s.row_factory = sqlite3.Row
    if con.execute('select 1 from sessions where id=?', (src_sid,)).fetchone():
        log('  18:30 会话已在真实库中，跳过')
        s.close()
        return
    proj_row = s.execute('select * from projects where id=?', (src_pid,)).fetchone()
    proj = dict(proj_row) if proj_row else {'id': src_pid, 'title': 'reagent-for-window',
                                             'workspace_path': r'D:\code\48reagent-for-window'}
    srows = [dict(r) for r in s.execute('select * from sessions where project_id=?', (src_pid,))]
    turns = [dict(r) for r in s.execute(
        'select * from turns where session_id in (select id from sessions where project_id=?)', (src_pid,))]
    # 磁盘目录：project/<pid>/sessions/<sid> → 真实库同一个项目下
    for row in srows:
        src_dir = os.path.join(TEST_DATA, 'project', src_pid, 'sessions', row['id'])
        dst_dir = os.path.join(DATA, 'project', SESSION_INTO_PROJECT, 'sessions', row['id'])
        if os.path.isdir(src_dir) and not os.path.isdir(dst_dir):
            os.makedirs(os.path.dirname(dst_dir), exist_ok=True)
            shutil.copytree(src_dir, dst_dir)
            log(f'  复制会话目录 -> {dst_dir}')
    # 行：目标项目不存在时才新建（并到已有同名 workspace 项目下）
    if con.execute('select 1 from projects where id=?', (SESSION_INTO_PROJECT,)).fetchone() is None:
        pcols = [r[1] for r in con.execute('PRAGMA table_info(projects)')]
        rec = {k: proj.get(k) for k in pcols if k in proj}
        rec['owner_id'] = NEW_USER
        con.execute(f'insert into projects ({",".join(rec)}) values ({",".join("?"*len(rec))})',
                    list(rec.values()))
        log('  新建项目行 %s' % SESSION_INTO_PROJECT[:8])
    scols = [r[1] for r in con.execute('PRAGMA table_info(sessions)')]
    for row in srows:
        rec = {k: row.get(k) for k in scols if k in row}
        rec['project_id'] = SESSION_INTO_PROJECT      # 并到同一个 workspace 项目，避免又多个重名项目
        rec['model_id'] = REAL_MODEL                  # 测试库的模型 id 在真实库不存在
        con.execute(f'insert or replace into sessions ({",".join(rec)}) values ({",".join("?"*len(rec))})',
                    list(rec.values()))
        log(f'  并入会话 {row["id"][:8]}（{row["title"][:24]}）')
    tcols = [r[1] for r in con.execute('PRAGMA table_info(turns)')]
    for row in turns:
        rec = {k: row.get(k) for k in tcols if k in row}
        rec['model_id'] = REAL_MODEL
        con.execute(f'insert or replace into turns ({",".join(rec)}) values ({",".join("?"*len(rec))})',
                    list(rec.values()))
    log(f'  并入 turns {len(turns)} 行')
    s.close()


def api_projects():
    """用库里现成的登录 token 校验界面真的能看到项目/会话。"""
    try:
        con = sqlite3.connect(f'file:{os.path.join(DATA, "web.db")}?mode=ro', uri=True)
        row = con.execute('select token from auth_sessions order by expires_at desc limit 1').fetchone()
        con.close()
    except Exception:
        return None
    if not row:
        return None
    req = urllib.request.Request(f'https://127.0.0.1:{PORT}/api/projects',
                                 headers={'Cookie': f'reagent_web_session={row[0]}'})
    try:
        with urllib.request.urlopen(req, context=CTX, timeout=10) as r:
            data = json.loads(r.read().decode('utf-8', 'replace') or '{}')
    except Exception as exc:
        return f'API 校验失败: {exc!r}'
    items = data.get('projects') if isinstance(data, dict) else data
    if isinstance(items, list):
        return f'API 可见项目 {len(items)} 个: ' + ', '.join(
            str((p or {}).get('title'))[:16] for p in items)
    return f'API 返回: {str(data)[:200]}'


def main():
    delay = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    if delay:
        log(f'等待 {delay}s 让 agent 把答复发出去 ...')
        time.sleep(delay)
    node = shutil.which('node') or r'D:\本地使用工具\NodeJS\node.exe'
    log('=' * 64)
    log('== 开始恢复（目标数据目录 %s）' % DATA)
    log('恢复前: ' + str(stats()))

    # 1) 杀旧宿主（它锁着 8787，且环境指向测试目录）
    log('停掉旧宿主 ...')
    kill_host()
    for _ in range(30):
        if not port_busy() and not healthy():
            break
        time.sleep(1)
    log('  端口 8787 已释放' if not port_busy() else '  ! 8787 仍被占用')
    time.sleep(2)

    # 2) 备份库
    ts = time.strftime('%Y%m%d-%H%M%S')
    bak = os.path.join(BACKUP, f'web.db.before-restoreall-{ts}')
    shutil.copy2(os.path.join(DATA, 'web.db'), bak)
    log('  已备份 -> ' + bak)

    # 3) 修库
    log('修库 ...')
    con = sqlite3.connect(os.path.join(DATA, 'web.db'))
    try:
        fix_owner(con)
        merge_today_session(con)
        con.commit()
        log('  完整性检查: ' + con.execute('pragma integrity_check').fetchone()[0])
    finally:
        con.close()
    log('恢复后: ' + str(stats()))

    # 4) 用干净环境启动
    log('启动服务（REAGENT_WEB_DATA_DIR=%s）...' % DATA)
    env = dict(os.environ, REAGENT_WEB_DATA_DIR=DATA, WEB_PORT=str(PORT))
    r = subprocess.run([node, 'launcher.mjs', 'start'], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=600)
    log(f'  start exit={r.returncode} {(r.stdout or "").strip()[-200:]} {(r.stderr or "").strip()[-200:]}')
    ok = False
    for _ in range(120):
        if healthy():
            ok = True
            break
        time.sleep(1)
    log('healthz 200 ✓' if ok else '!! 服务未起来，请手动 C:\\reagent\\start.cmd')
    if ok:
        log('接口校验: ' + str(api_projects()))
        log('最终: ' + str(stats()))
    log('== 结束')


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
