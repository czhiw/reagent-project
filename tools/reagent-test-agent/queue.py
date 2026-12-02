#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""ReAgent 打包验收测试队列：原子读写、状态机、单执行者锁。

只操作 D:\\code\\48reagent-for-window\\.agent-queue 下的文件；
不执行 shell、不调用 LLM、不接触真实数据目录。
"""
import json
import os
import re
import time
import uuid

QUEUE_ROOT = r'D:\code\48reagent-for-window\.agent-queue'
INBOX = os.path.join(QUEUE_ROOT, 'inbox')
OUTBOX = os.path.join(QUEUE_ROOT, 'outbox')
LOCK = os.path.join(QUEUE_ROOT, 'worker.lock')

VALID_STATES = ('pending', 'running', 'done', 'failed', 'timeout')
VALID_SCOPES = ('static', 'isolated', 'both')
VERSION_RE = re.compile(r'^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?$')
ID_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')


class QueueError(ValueError):
    pass


def _ensure_dirs():
    os.makedirs(INBOX, exist_ok=True)
    os.makedirs(OUTBOX, exist_ok=True)


def _atomic_write_json(path, obj):
    _ensure_dirs()
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _atomic_write_text(path, text):
    _ensure_dirs()
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _now():
    return time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime())


def _task_path(task_id):
    if not ID_RE.match(task_id or ''):
        raise QueueError('invalid task id')
    return os.path.join(INBOX, task_id + '.json')


def _read_task(task_id):
    p = _task_path(task_id)
    if not os.path.isfile(p):
        return None
    try:
        with open(p, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        # 半截 / 损坏文件：不删，交给人工；返回 None 让调用方明确报错
        return None


def submit(version, scope, notes=''):
    """登记一个待验收任务，返回 task dict。"""
    if not isinstance(version, str) or not VERSION_RE.match(version):
        raise QueueError('version must look like 0.6.9')
    if scope not in VALID_SCOPES:
        raise QueueError('scope must be one of ' + ', '.join(VALID_SCOPES))
    if not isinstance(notes, str):
        raise QueueError('notes must be a string')
    if len(notes) > 2000:
        raise QueueError('notes too long (max 2000)')
    task_id = str(uuid.uuid4())
    task = {
        'id': task_id,
        'version': version,
        'scope': scope,
        'notes': notes,
        'state': 'pending',
        'createdAt': _now(),
        'claimedAt': None,
        'finishedAt': None,
        'summary': None,
        'error': None,
        'hb': None,
    }
    _atomic_write_json(_task_path(task_id), task)
    return task


def update(task_id, **fields):
    """原地更新任务字段（原子写）。禁止改 id。"""
    task = _read_task(task_id)
    if task is None:
        raise QueueError('task not found')
    if 'id' in fields:
        raise QueueError('id is immutable')
    if 'state' in fields and fields['state'] not in VALID_STATES:
        raise QueueError('invalid state')
    task.update(fields)
    _atomic_write_json(_task_path(task_id), task)
    return task


def get(task_id):
    return _read_task(task_id)


def list_tasks(limit=20):
    _ensure_dirs()
    out = []
    for name in os.listdir(INBOX):
        if not name.endswith('.json'):
            continue
        try:
            with open(os.path.join(INBOX, name), 'r', encoding='utf-8') as f:
                t = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(t, dict) or 'id' not in t:
            continue
        out.append(t)
    out.sort(key=lambda t: t.get('createdAt') or '', reverse=True)
    return out[:max(1, min(limit, 100))]


def pending_tasks():
    return [t for t in list_tasks(limit=100) if t.get('state') == 'pending']


def report_path(task_id):
    if not ID_RE.match(task_id or ''):
        raise QueueError('invalid task id')
    return os.path.join(OUTBOX, task_id + '.md')


def write_report(task_id, text):
    """写报告全文（Markdown）。"""
    if not isinstance(text, str) or not text.strip():
        raise QueueError('report text empty')
    _atomic_write_text(report_path(task_id), text)


def read_report(task_id):
    p = report_path(task_id)
    if not os.path.isfile(p):
        return None
    with open(p, 'r', encoding='utf-8') as f:
        return f.read()


def acquire_lock():
    """O_CREAT|O_EXCL 抢锁；返回 True 表示抢到。"""
    _ensure_dirs()
    try:
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(json.dumps({'pid': os.getpid(), 'at': _now()}, ensure_ascii=False))
    return True


def release_lock():
    try:
        os.remove(LOCK)
        return True
    except FileNotFoundError:
        return False


def lock_age_seconds():
    try:
        return time.time() - os.path.getmtime(LOCK)
    except OSError:
        return None
