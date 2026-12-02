#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""验收 worker：由 MCP server 同步调用，立即执行测试并返回报告。

也可手工跑处理 pending 队列：
    python worker.py            # 处理最早的 pending 任务
    python worker.py --dry-run  # 只报告要做什么，不改状态

安全边界（与 self-preservation 铁律一致）：
  * 不运行任何安装/卸载 exe；不按端口杀进程；不碰真实数据目录；
  * 只在 build\\tmp\\ReagentTest* 隔离目录做逻辑测试；
  * 所有路径只读，绝不删除任何非测试目录。
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import queue as q

ROOT = r'D:\code\48reagent-for-window'
RELEASE = os.path.join(ROOT, 'release')
PAYLOAD = os.path.join(ROOT, r'build\payload\bin')
STAGE = os.path.join(ROOT, r'build\stage\bin')
LANDING = os.path.join(ROOT, r'landing\reagent.html')
OVERVIEW = os.path.join(ROOT, r'release\版本列表与功能更新总览.md')

CHECKS = []


def chk(name, cond, detail=''):
    CHECKS.append((name, bool(cond), detail))
    return bool(cond)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest().upper()


def scope_static(version):
    """静态验收：产物 / 脚本一致性 / 文档同步 / 落地页漂移。只读。"""
    CHECKS.clear()
    exe = os.path.join(RELEASE, 'Reagent-Setup-%s-x64.exe' % version)
    doc = os.path.join(RELEASE, '版本说明-v%s.md' % version)

    chk('安装包存在', os.path.isfile(exe), exe)
    if not os.path.isfile(exe):
        return
    size = os.path.getsize(exe)
    digest = sha256(exe)
    chk('版本说明存在', os.path.isfile(doc), doc)
    if os.path.isfile(doc):
        text = open(doc, encoding='utf-8').read()
        m_size = re.search(r'([\d,]+)\s*字节', text)
        m_sha = re.search(r'SHA256[^\n]*?`([0-9A-Fa-f]{64})`', text)
        doc_size = int(m_size.group(1).replace(',', '')) if m_size else None
        chk('exe 字节数与说明一致', doc_size == size,
            'exe=%d doc=%s' % (size, doc_size))
        chk('exe SHA256 与说明一致',
            bool(m_sha) and m_sha.group(1).upper() == digest,
            'exe=%s doc=%s' % (digest, m_sha.group(1) if m_sha else None))

    # payload 与 stage 的关键脚本一致性
    for name in ('killbypath.py', 'killall.cmd', 'diagnose.cmd', 'server.py'):
        a, b = os.path.join(PAYLOAD, name), os.path.join(STAGE, name)
        if not os.path.isfile(b):
            continue          # server.py 不在 stage，属正常
        same = os.path.isfile(a) and sha256(a) == sha256(b)
        chk('payload=stage: %s' % name, same,
            'payload=%s stage=%s' % (sha256(a)[:12] if os.path.isfile(a) else 'missing',
                                     sha256(b)[:12]))

    # release exe 数与总览声明的版本数
    exe_count = len([n for n in os.listdir(RELEASE)
                     if re.match(r'Reagent-Setup-[\d.]+-x64\.exe$', n)])
    ov = open(OVERVIEW, encoding='utf-8').read() if os.path.isfile(OVERVIEW) else ''
    m = re.search(r'共\s*(\d+)\s*个', ov)
    chk('总览版本数与 release 实际 exe 数一致',
        bool(m) and int(m.group(1)) == exe_count,
        'overview=%s actual=%d' % (m.group(1) if m else None, exe_count))
    chk('总览已收录该版本', ('v' + version) in ov or (version + '（最新）') in ov,
        'version=%s' % version)

    # 落地页漂移（只报告，不改）
    html = open(LANDING, encoding='utf-8', errors='replace').read()
    m2 = re.search(r"DOWNLOAD_URL\s*=\s*'([^']+)'", html)
    landing_ver = None
    if m2:
        mm = re.search(r'([\d.]+)-x64', m2.group(1))
        landing_ver = mm.group(1) if mm else None
    chk('落地页下载版本与最新一致（不一致仅报告）', landing_ver == version,
        'landing=%s latest=%s（漂移属已知待办，不擅自改）' % (landing_ver, version))


def scope_isolated(version):
    """隔离目录测试：真实执行已有的清理逻辑测试脚本（不跑安装器）。

    test-v069-cleanup.py 全程只用 build\\tmp\\ReagentTest69 假目录 +
    假端口 59999，绝不碰 8787/8001/8799 与真实数据目录；结束自动清理。
    """
    CHECKS.clear()
    script = os.path.join(ROOT, r'build\tools\test-v069-cleanup.py')
    chk('隔离测试脚本存在', os.path.isfile(script), script)
    if not os.path.isfile(script):
        return
    # 用与 server 相同的解释器：实测 C:\Python312 (3.12.1) 会让 S8 出现
    # 40/41 的脆弱项，而 3.12.14 稳定 41/41。保持一致可复现。
    py = sys.executable
    try:
        r = subprocess.run([py, script], capture_output=True, text=True,
                           encoding='utf-8', errors='replace', timeout=240)
        out = (r.stdout or '') + (r.stderr or '')
        chk('隔离测试脚本退出码为 0', r.returncode == 0,
            'rc=%d' % r.returncode)
        m = re.search(r'(\d+)\s*/\s*(\d+)\s*passed', out)
        if m:
            chk('隔离测试全部通过', m.group(1) == m.group(2),
                '%s/%s' % (m.group(1), m.group(2)))
        else:
            chk('隔离测试输出可解析', False, 'no "N/M passed" in output')
        # 只认 "FAILED:" 列表里的项；输出里其它 "- xxx" 行不是失败
        mf = re.search(r'FAILED:\s*\n((?:\s*-\s+.+\n?)+)', out)
        failed = re.findall(r'^\s*-\s+(.+)$', mf.group(1), re.M) if mf else []
        chk('隔离测试无 FAIL 项', not failed,
            '; '.join(failed[:5]) if failed else 'none')
        # 宿主安全阀：脚本自身会断言 8787/8001/8799 监听仍存活
        chk('隔离测试确认宿主监听仍存活',
            'S8 宿主监听进程仍存活' in out and '  PASS  ' in out,
            'guard assertion present')
    except subprocess.TimeoutExpired:
        chk('隔离测试在 240s 内完成', False, 'timeout')
    except Exception as ex:
        chk('隔离测试可执行', False, '%s: %s' % (type(ex).__name__, ex))


def render_report(task):
    passed = sum(1 for _, ok, _ in CHECKS if ok)
    total = len(CHECKS)
    lines = [
        '# ReAgent 打包验收报告',
        '',
        '- 任务 id：`%s`' % task['id'],
        '- 版本：`v%s`' % task['version'],
        '- 范围：`%s`' % task['scope'],
        '- 备注：%s' % (task.get('notes') or '（无）'),
        '- 结论：**%d / %d 项通过**%s' % (passed, total,
                                   '（全部通过）' if passed == total else '，有未通过项'),
        '',
        '## 逐项结果',
        '',
        '| 项 | 结果 | 说明 |',
        '|---|---|---|',
    ]
    for name, ok, detail in CHECKS:
        lines.append('| %s | %s | %s |' % (
            name.replace('|', '\\|'), 'PASS' if ok else 'FAIL',
            str(detail).replace('|', '\\|').replace('\n', ' ')[:300]))
    lines += [
        '',
        '## 未做项 / 边界',
        '',
        '- 未运行任何安装或卸载程序（8787 工作台自身监听 8787，`killall` 会结束它）。',
        '- 未触碰真实数据目录 `D:\\ReagentData66`，未杀任何宿主进程。',
        '- 真实安装级 E2E 需在远程机 192.168.7.89 验收。',
        '- `isolated` 范围在 `build\\tmp\\ReagentTest69` 假目录 + 假端口 59999 下执行，结束自动清理。',
        '',
    ]
    return '\n'.join(lines), passed, total


def run_task(task):
    """同步执行一个任务，返回 (report, passed, total, error)。

    供 MCP server 的 submit_test 直接调用：登记 → running → 跑检查 →
    写报告 → done/failed → 释放锁。**不依赖定时任务、不依赖本会话之外的任何进程。**
    """
    if not q.acquire_lock():
        age = q.lock_age_seconds()
        if age is not None and age > 1800:
            q.release_lock()
            if not q.acquire_lock():
                return None, 0, 0, '无法取得 worker.lock'
        else:
            return None, 0, 0, '已有测试正在执行，请稍后重试'
    try:
        q.update(task['id'], state='running', claimedAt=q._now(), hb=q._now())
        if task['scope'] in ('static', 'both'):
            scope_static(task['version'])
        saved = list(CHECKS) if task['scope'] == 'both' else None
        if task['scope'] in ('isolated', 'both'):
            scope_isolated(task['version'])       # 内部会 clear()
        if saved is not None:
            CHECKS[:] = saved + CHECKS            # both：合并 static + isolated
        report, passed, total = render_report(task)
        q.write_report(task['id'], report)
        q.update(task['id'], state='done', finishedAt=q._now(),
                 summary='%d/%d 通过' % (passed, total), error=None)
        return report, passed, total, None
    except Exception:
        err = traceback.format_exc(limit=5)
        try:
            q.update(task['id'], state='failed', finishedAt=q._now(),
                     summary='执行异常', error=err)
        except Exception:
            pass
        return None, 0, 0, err
    finally:
        q.release_lock()


def process_one(dry_run=False):
    pend = q.pending_tasks()
    if not pend:
        print('无待处理测试任务')
        return None
    task = pend[0]                     # 按 createdAt 升序：list_tasks 倒序，取最早
    pend_sorted = sorted(pend, key=lambda t: t.get('createdAt') or '')
    task = pend_sorted[0]
    print('处理任务 %s (v%s, %s)' % (task['id'], task['version'], task['scope']))
    if dry_run:
        print('  dry-run：不抢锁、不写状态')
        return task
    if not q.acquire_lock():
        age = q.lock_age_seconds()
        if age is not None and age > 1800:
            print('  worker.lock 超过 30 分钟，判定为遗留锁，清理后重试')
            q.release_lock()
            if not q.acquire_lock():
                print('  仍抢不到锁，跳过')
                return None
        else:
            print('  已有 worker 在跑，跳过')
            return None
    try:
        q.update(task['id'], state='running', claimedAt=q._now(), hb=q._now())
        if task['scope'] in ('static', 'both'):
            scope_static(task['version'])
        if task['scope'] in ('isolated', 'both'):
            scope_isolated(task['version'])
        report, passed, total = render_report(task)
        q.write_report(task['id'], report)
        q.update(task['id'], state='done', finishedAt=q._now(),
                 summary='%d/%d 通过' % (passed, total), error=None)
        print('  完成：%d/%d 通过，报告 %s' % (passed, total, q.report_path(task['id'])))
        return task
    except Exception:
        err = traceback.format_exc(limit=5)
        try:
            q.update(task['id'], state='failed', finishedAt=q._now(),
                     summary='worker 异常', error=err)
        except Exception:
            pass
        print('  失败：\n' + err)
        return task
    finally:
        q.release_lock()


if __name__ == '__main__':
    dry = '--dry-run' in sys.argv
    process_one(dry_run=dry)
