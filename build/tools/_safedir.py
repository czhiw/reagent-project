"""测试目录安全守卫（2026-11-09 加入）。

背景事故：v0.6.6 的测试脚本把 `D:\\ReagentData66` 当成"测试数据目录"，
而这个路径正是 HKCU\\Environment 里 `REAGENT_WEB_DATA_DIR` 指向的**真实使用中的
数据目录**（里面装着会话记录、web.db、项目、附件）。脚本开头 `shutil.rmtree(DATA)`
直接把真实数据删干净了，会话历史不可恢复。

本模块用于所有安装/卸载类测试：
    from _safedir import test_dir, rmtree_test
    DATA = test_dir(r'D:\\ReagentTestData66', kind='data', mark=True)
    rmtree_test(DATA)          # 带白名单校验的删除

规则：
1. 必须是绝对路径，深度 >= 2，不能是盘符根 / 受保护目录名；
2. 目录名必须以 `ReagentTest` 开头（数据目录用 `ReagentTestData*`）；
3. 不得等于环境变量 `REAGENT_WEB_DATA_DIR`、`%LOCALAPPDATA%\\Reagent[\\data]` 等真实目录；
4. 目录里若有 web.lock / web.pid，说明正被实例使用 → 拒绝；
5. 目录里若像真实数据（web.db + project/）且没有测试标记文件 `.reagent-test-dir` → 拒绝删除。
校验失败直接 SystemExit(2)，宁可测试红，也不动真实数据。
"""
import os
import re
import shutil
import sys

MARKER = '.reagent-test-dir'

# 真实数据目录的已知位置（命中即拒绝）
LIVE_CANDIDATES = [
    os.environ.get('REAGENT_WEB_DATA_DIR'),
    os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Reagent', 'data'),
    os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Reagent'),
    r'C:\reagent\data',
]

TEST_NAME_RE = re.compile(r'^ReagentTest[A-Za-z0-9_.-]*$', re.IGNORECASE)

DENY_NAMES = {
    'windows', 'users', 'program files', 'program files (x86)', 'programdata',
    'system volume information', '\u0024recycle.bin', 'recycle.bin', 'reagent',
    'reagentdata', 'documents', 'desktop', 'downloads', 'appdata', 'temp', 'tmp',
}


def _norm(p):
    return os.path.normcase(os.path.abspath(os.path.expandvars(p))).rstrip('\\')


def _is_live_data_dir(p):
    for cand in LIVE_CANDIDATES:
        if cand and _norm(cand) == p:
            return f'与环境变量/默认数据目录重合：{cand}'
    if os.path.isfile(os.path.join(p, 'web.lock')):
        return '目录里有 web.lock（正被一个实例使用）'
    if os.path.isfile(os.path.join(p, 'web.pid')):
        return '目录里有 web.pid（正被一个实例使用）'
    return None


def _looks_like_real_data(p):
    return os.path.isfile(os.path.join(p, 'web.db')) and os.path.isdir(os.path.join(p, 'project'))


def _fail(raw, problems):
    sys.stderr.write('\n[安全中止] 拒绝把 %r 当作测试目录：\n' % raw)
    for i, msg in enumerate(problems, 1):
        sys.stderr.write(f'  {i}) {msg}\n')
    sys.stderr.write('  提示：测试数据目录请用形如 D:\\ReagentTestData66 的专用路径，'
                     '绝不要指向 REAGENT_WEB_DATA_DIR 指向的真实目录。\n\n')
    raise SystemExit(2)


def test_dir(path, kind='data', mark=False, allow_real_data=False):
    """校验（并规范化）一个测试专用目录；kind: data / install / any。

    mark=True 时写入测试标记文件。"""
    p = _norm(path)
    problems = []

    drive, tail = os.path.splitdrive(p)
    if not drive or not tail.strip('\\'):
        problems.append('不是有效的深路径（不能是盘符根目录）')

    base = os.path.basename(p)
    if base.lower() in DENY_NAMES:
        problems.append(f'目录名 {base!r} 属于受保护位置')
    if not TEST_NAME_RE.match(base, ):
        problems.append(f'目录名 {base!r} 不以 ReagentTest 开头，不允许用于测试')
    if kind == 'data' and not base.lower().startswith('reagenttestdata'):
        problems.append(f'数据目录名应为 ReagentTestData*，实际 {base!r}')

    live = _is_live_data_dir(p)
    if live:
        problems.append(live)

    looks_real = _looks_like_real_data(p)
    marked = os.path.isfile(os.path.join(p, MARKER))
    if looks_real and not (marked or allow_real_data):
        problems.append('目标含 web.db + project/ 且无测试标记文件，形似真实数据，拒绝操作')

    if problems:
        _fail(path, problems)

    if mark:
        os.makedirs(p, exist_ok=True)
        with open(os.path.join(p, MARKER), 'w', encoding='utf-8') as fh:
            fh.write('reagent test directory, safe to delete\n')
    return os.path.abspath(os.path.expandvars(path))


def rmtree_test(path, kind='any'):
    """带校验的递归删除：只删 ReagentTest* 专用目录（含测试标记或非真实数据）。

    kind 默认 'any'，即不再要求“数据目录名必须以 ReagentTestData 开头”。"""
    p = test_dir(path, kind=kind)
    if os.path.exists(p):
        shutil.rmtree(p, ignore_errors=True)
    return p
