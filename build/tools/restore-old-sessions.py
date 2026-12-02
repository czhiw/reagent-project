"""把旧数据目录里的项目/会话迁移回当前数据目录（只增不改）。

背景：2026-11-09 测试脚本误删了 D:\\ReagentData66（当前实例数据目录），
但 C:\\reagent\\data（该实例早期使用的默认数据目录）仍在，里面有 10-26~11-06 的
项目与会话。本脚本把它按 GUID 增量合并回去：

  1. 备份当前 web.db 到备份目录；
  2. 复制 project/<id>/ 目录（已存在的项目目录跳过，不覆盖）；
  3. 按 ID 做 INSERT OR IGNORE 迁移 projects / sessions / turns / session_attachments；
     旧会话引用的旧 model_id 映射为当前默认模型，避免外键悬空。

用法：
  python build/tools/restore-old-sessions.py [--dry-run]
"""
import os
import shutil
import sqlite3
import sys
import time

SRC_DATA = r'C:\reagent\data'
DST_DATA = os.environ.get('REAGENT_WEB_DATA_DIR') or r'D:\ReagentData66'
BACKUP_DIR = r'D:\Backup-reagent-20261109'

TABLES = ['projects', 'sessions', 'turns', 'session_attachments']

DRY = '--dry-run' in sys.argv


def cols(con, table):
    return [r[1] for r in con.execute(f'PRAGMA table_info({table})')]


def main():
    print(f'源     : {SRC_DATA}')
    print(f'目标   : {DST_DATA}')
    print(f'备份   : {BACKUP_DIR}')
    print('模式   :', 'DRY-RUN（不改动）' if DRY else '实际执行')

    src_db = os.path.join(SRC_DATA, 'web.db')
    dst_db = os.path.join(DST_DATA, 'web.db')
    for p in (src_db, dst_db):
        if not os.path.isfile(p):
            sys.exit(f'缺少数据库：{p}')

    os.makedirs(BACKUP_DIR, exist_ok=True)
    if not DRY:
        stamp = time.strftime('%Y%m%d-%H%M%S')
        bak = os.path.join(BACKUP_DIR, f'web.db.before-merge-{stamp}')
        shutil.copy2(dst_db, bak)
        for ext in ('-wal', '-shm'):
            if os.path.isfile(dst_db + ext):
                shutil.copy2(dst_db + ext, bak + ext)
        print('已备份当前库 ->', bak)

    o = sqlite3.connect(f'file:{src_db}?mode=ro', uri=True)
    n = sqlite3.connect(dst_db, timeout=60)
    n.execute('PRAGMA busy_timeout=60000')

    src_projects = o.execute('select id, title from projects').fetchall()
    dst_projects = {r[0] for r in n.execute('select id from projects')}
    todo = [r for r in src_projects if r[0] not in dst_projects]
    print(f'源项目 {len(src_projects)} 个，目标已有 {len(dst_projects)} 个，需迁移 {len(todo)} 个：')
    for pid, title in todo:
        print(f'  - {title} ({pid})')

    default_model = n.execute('select id from model where is_default=1 limit 1').fetchone()
    default_model = default_model[0] if default_model else None
    print('默认模型 ->', default_model)

    # 1) 复制项目目录（只补不覆盖）
    copied = []
    for pid, title in todo:
        s = os.path.join(SRC_DATA, 'project', pid)
        d = os.path.join(DST_DATA, 'project', pid)
        if not os.path.isdir(s):
            print(f'  ! 源目录缺失，跳过：{s}')
            continue
        if os.path.exists(d):
            print(f'  · 目标已存在，跳过复制：{d}')
            continue
        if DRY:
            print(f'  · [dry] 复制 {s} -> {d}')
            continue
        shutil.copytree(s, d)
        copied.append(pid)
        print(f'  ✓ 复制 {title} -> {d}')

    # 2) 迁移数据库行
    stats = {}
    for table in TABLES:
        sc = set(cols(o, table))
        nc = cols(n, table)
        common = [c for c in nc if c in sc]
        if not common:
            print(f'  ! {table} 无公共列，跳过')
            continue
        rows = o.execute(f'select {",".join(common)} from {table}').fetchall()
        idx = {c: i for i, c in enumerate(common)}
        ins = 0
        skipped = 0
        for row in rows:
            row = list(row)
            # 旧模型已不在新库：映射到当前默认模型
            for c in ('model_id',):
                if c in idx and row[idx[c]] not in (None, '') and default_model:
                    exists = n.execute('select 1 from model where id=?', (row[idx[c]],)).fetchone()
                    if not exists:
                        row[idx[c]] = default_model
            if DRY:
                skipped += 1
                continue
            ph = ','.join('?' * len(common))
            cur = n.execute(
                f'insert or ignore into {table} ({",".join(common)}) values ({ph})', row)
            if cur.rowcount:
                ins += 1
            else:
                skipped += 1
        stats[table] = (ins, skipped)
        print(f'  {table}: 新增 {ins} 行，已存在/跳过 {skipped} 行')

    if not DRY:
        n.commit()
        n.execute('PRAGMA optimize') if False else None

    print('\n--- 迁移后目标库统计 ---')
    for table in TABLES:
        cnt = n.execute(f'select count(*) from {table}').fetchone()[0]
        print(f'  {table}: {cnt}')
    print('  会话列表:')
    for r in n.execute('select s.id, s.title, s.created_at from sessions s order by s.created_at'):
        print('   ', r[2][:16], r[1][:40], r[0][:8])
    if DRY:
        print('\nDRY-RUN 结束，未做任何改动。')
    else:
        print('\n完成。刷新工作台（F5）即可看到恢复的项目/会话。')


if __name__ == '__main__':
    main()
