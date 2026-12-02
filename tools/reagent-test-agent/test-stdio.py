#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""真实 stdio 端到端：起 server.py 子进程，按 MCP 帧序发消息并校验响应。

不重启 8787，不依赖定时任务。
"""
import json
import os
import subprocess
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, 'server.py')
PY = r'C:\Python312\python.exe'
if not os.path.isfile(PY):
    PY = sys.executable

results = []


def rec(name, cond, detail=''):
    ok = bool(cond)
    results.append((name, ok))
    print(('  PASS  ' if ok else '  FAIL  ') + name + (('  | ' + detail) if detail else ''))
    return ok


def main():
    p = subprocess.Popen([PY, SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, encoding='utf-8',
                         bufsize=1, env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    seq = 0

    def rpc(method, params=None, notification=False):
        nonlocal seq
        seq += 1
        msg = {'jsonrpc': '2.0', 'method': method, 'params': params or {}}
        if not notification:
            msg['id'] = seq
        p.stdin.write(json.dumps(msg, ensure_ascii=False) + '\n')
        p.stdin.flush()
        if notification:
            return None
        line = p.stdout.readline()
        if not line:
            return None
        return json.loads(line)

    try:
        r = rpc('initialize', {'protocolVersion': '2024-11-05',
                               'capabilities': {}, 'clientInfo': {'name': 'stdio-test', 'version': '1'}})
        rec('stdio initialize 成功', r and r['result']['serverInfo']['name'] == 'reagent-test-agent')
        rpc('notifications/initialized', notification=True)
        r = rpc('tools/list')
        rec('stdio tools/list 返回 3 个 tool', r and len(r['result']['tools']) == 3)
        r = rpc('tools/call', {'name': 'submit_test',
                               'arguments': {'version': '0.6.9', 'scope': 'static',
                                             'notes': 'stdio e2e 自测'}})
        body = json.loads(r['result']['content'][0]['text'])
        tid = body['id']
        rec('stdio submit_test 同步执行完成并返回报告',
            q_id_ok(tid) and body['state'] == 'done' and
            '# ReAgent' in body.get('report', ''),
            'state=%s summary=%s' % (body.get('state'), body.get('summary')))
        r = rpc('tools/call', {'name': 'get_result', 'arguments': {'id': tid}})
        rec('stdio get_result 能查到 done',
            json.loads(r['result']['content'][0]['text'])['state'] == 'done')
        r = rpc('tools/call', {'name': 'list_tests', 'arguments': {}})
        rec('stdio list_tests 含该任务',
            any(t['id'] == tid for t in json.loads(r['result']['content'][0]['text'])['tasks']))
        r = rpc('ping')
        rec('stdio ping 正常', r and r['result'] == {})
        # 畸形帧不崩进程
        p.stdin.write('{not json}\n')
        p.stdin.flush()
        line = p.stdout.readline()
        rec('畸形 JSON 返回 Parse error 且进程存活',
            'Parse error' in line and p.poll() is None, line.strip()[:120])
        r = rpc('tools/call', {'name': 'get_result', 'arguments': {'id': tid}})
        rec('畸形帧之后仍能正常响应', json.loads(r['result']['content'][0]['text'])['state'] == 'done')
    finally:
        try:
            p.stdin.close()
            p.wait(timeout=10)
        except Exception:
            p.kill()
        err = p.stderr.read()
        rec('server 子进程 stderr 为空', not err.strip(), err.strip()[:300])

    # 清理本任务 + 之前遗留的测试任务
    sys.path.insert(0, HERE)
    import queue as q
    removed = 0
    for n in os.listdir(q.INBOX):
        if not n.endswith('.json'):
            continue
        try:
            t = json.load(open(os.path.join(q.INBOX, n), encoding='utf-8'))
        except Exception:
            continue
        if t.get('notes', '').startswith('stdio e2e') or t.get('notes') == '协议层自测':
            os.remove(os.path.join(q.INBOX, n))
            rp = q.report_path(t['id'])
            if os.path.exists(rp):
                os.remove(rp)
            removed += 1
    rec('测试任务已清理（%d 个）' % removed, True)
    if os.path.exists(q.LOCK):
        os.remove(q.LOCK)

    total = len(results)
    passed = sum(1 for _, ok in results if ok)
    print('\n==================== RESULT ====================')
    print('  %d / %d passed' % (passed, total))
    for n, ok in results:
        if not ok:
            print('    FAILED: ' + n)
    print('================================================')
    return 0 if passed == total else 1


def q_id_ok(s):
    try:
        uuid.UUID(s)
        return True
    except Exception:
        return False


if __name__ == '__main__':
    sys.exit(main())
