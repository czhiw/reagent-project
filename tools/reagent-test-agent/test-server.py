#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""MCP server 协议层 + 队列状态机测试（纯进程内调用，不启 8787）。"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import queue as q
import server as s

results = []


def rec(name, cond, detail=''):
    ok = bool(cond)
    results.append((name, ok))
    print(('  PASS  ' if ok else '  FAIL  ') + name + (('  | ' + detail) if detail else ''))
    return ok


def call(method, params=None, rid=1):
    return s.handle({'jsonrpc': '2.0', 'id': rid, 'method': method,
                     'params': params or {}})


def main():
    print('=== A. MCP 协议帧 ===')
    r = call('initialize', {'protocolVersion': '2024-11-05', 'capabilities': {},
                            'clientInfo': {'name': 'test', 'version': '1'}})
    rec('initialize 返回 protocolVersion + serverInfo',
        r['result']['protocolVersion'] == '2024-11-05' and
        r['result']['serverInfo']['name'] == 'reagent-test-agent',
        json.dumps(r['result'], ensure_ascii=False)[:200])
    rec('initialize 声明 tools 能力', 'tools' in r['result']['capabilities'])

    r = call('tools/list')
    names = [t['name'] for t in r['result']['tools']]
    rec('tools/list 恰好 3 个 tool', names == ['submit_test', 'get_result', 'list_tests'],
        str(names))
    rec('每个 tool 都有 inputSchema',
        all('inputSchema' in t for t in r['result']['tools']))

    rec('notification（无 id）不回复',
        s.handle({'jsonrpc': '2.0', 'method': 'notifications/initialized'}) is None)
    rec('未知方法返回 -32601', call('nope')['error']['code'] == -32601)
    rec('jsonrpc 版本不符返回 -32600',
        s.handle({'jsonrpc': '1.0', 'id': 9, 'method': 'ping'})['error']['code'] == -32600)
    rec('ping 返回空 result', call('ping')['result'] == {})

    print('\n=== B. submit_test 参数校验 ===')
    bad = [
        ('version 非法', {'version': '../../etc', 'scope': 'static'}),
        ('scope 非法', {'version': '0.6.9', 'scope': 'rm -rf'}),
        ('缺 version', {'scope': 'static'}),
        ('缺 scope', {'version': '0.6.9'}),
        ('多余参数', {'version': '0.6.9', 'scope': 'static', 'cmd': 'calc'}),
        ('notes 非字符串', {'version': '0.6.9', 'scope': 'static', 'notes': 123}),
        ('arguments 非对象', None),
    ]
    for label, args in bad:
        r = s.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                      'params': {'name': 'submit_test', 'arguments': args}})
        rec(label + ' 被结构化拒绝且不崩溃',
            r['result']['isError'] is True and '参数错误' in r['result']['content'][0]['text'],
            r['result']['content'][0]['text'][:120])
    r = s.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                  'params': {'name': 'unknown_tool', 'arguments': {}}})
    rec('未知 tool 被结构化拒绝', r['result']['isError'] is True)

    print('\n=== C. 同步提交 / 查询 / 列表 ===')
    r = s.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                  'params': {'name': 'submit_test',
                             'arguments': {'version': '0.6.9', 'scope': 'static',
                                           'notes': '协议层自测'}}})
    body = json.loads(r['result']['content'][0]['text'])
    tid = body['id']
    rec('submit_test 同步返回 done + 报告全文',
        q.ID_RE.match(tid) is not None and body['state'] == 'done' and
        '# ReAgent 打包验收报告' in body.get('report', ''),
        'state=%s summary=%s report_len=%d' %
        (body.get('state'), body.get('summary'), len(body.get('report', ''))))
    rec('submit_test 返回 passed/total/allPassed',
        body.get('passed') == body.get('total') and body.get('allPassed') is True,
        'passed=%s total=%s' % (body.get('passed'), body.get('total')))
    rec('submit_test 不返回 shell/路径类字段',
        set(body.keys()) == {'id', 'state', 'version', 'scope', 'summary',
                             'passed', 'total', 'allPassed', 'report', 'message'})
    rec('同步调用不标 isError（全部通过时）', r['result']['isError'] is False)

    r = s.handle({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
                  'params': {'name': 'get_result', 'arguments': {'id': tid}}})
    body2 = json.loads(r['result']['content'][0]['text'])
    rec('get_result 复查仍为 done 且带报告',
        body2['state'] == 'done' and '# ReAgent' in body2.get('report', ''))
    r2 = s.handle({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
                   'params': {'name': 'get_result', 'arguments': {'id': tid}}})
    rec('get_result 重复调用结果一致',
        json.loads(r2['result']['content'][0]['text'])['state'] == 'done')

    r = s.handle({'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call',
                  'params': {'name': 'get_result',
                             'arguments': {'id': '00000000-0000-0000-0000-000000000000'}}})
    rec('不存在的 id 返回 isError', r['result']['isError'] is True)
    r = s.handle({'jsonrpc': '2.0', 'id': 5, 'method': 'tools/call',
                  'params': {'name': 'get_result', 'arguments': {'id': '../etc'}}})
    rec('非法 id 被拒绝而非抛异常', r['result']['isError'] is True)

    r = s.handle({'jsonrpc': '2.0', 'id': 6, 'method': 'tools/call',
                  'params': {'name': 'list_tests', 'arguments': {}}})
    lst = json.loads(r['result']['content'][0]['text'])
    rec('list_tests 能看到刚提交的任务',
        any(t['id'] == tid for t in lst['tasks']), 'count=%d' % lst['count'])

    print('\n=== D. 队列状态机 / 原子写 / 锁 ===')
    rec('同步执行后 inbox 里是合法 JSON 且无残留 .tmp',
        os.path.isfile(q._task_path(tid)) and
        not any(n.endswith('.tmp') for n in os.listdir(q.INBOX)))
    rec('同步执行后报告已写入且可读',
        (q.read_report(tid) or '').startswith('# ReAgent 打包验收报告'))
    rec('报告无残留 .tmp',
        not any(n.endswith('.tmp') for n in os.listdir(q.OUTBOX)))
    rec('同步执行后 worker.lock 已释放', not os.path.exists(q.LOCK))
    rec('同步执行后任务 state 为 done', q.get(tid)['state'] == 'done')

    # 用独立任务测 update / 非法状态保护（不破坏 tid 的真实报告）
    t2 = q.submit('0.6.9', 'static', '状态机自测')
    q.update(t2['id'], state='running', claimedAt='2026-11-11T12:00:00+0800')
    rec('update 能置 running', q.get(t2['id'])['state'] == 'running')
    try:
        q.update(t2['id'], state='nonsense')
        rec('非法 state 被拒绝', False)
    except q.QueueError:
        rec('非法 state 被拒绝', True)
    try:
        q.update(t2['id'], id='hacked')
        rec('id 不可改', False)
    except q.QueueError:
        rec('id 不可改', True)
    q.write_report(t2['id'], '# 报告\n\n全部通过\n')
    rec('报告写入且可读', q.read_report(t2['id']).startswith('# 报告'))
    q.update(t2['id'], state='done', finishedAt='2026-11-11T12:05:00+0800',
             summary='6/6 通过')
    rec('update 能置 done + summary', q.get(t2['id'])['state'] == 'done')
    r = s.handle({'jsonrpc': '2.0', 'id': 7, 'method': 'tools/call',
                  'params': {'name': 'get_result', 'arguments': {'id': t2['id']}}})
    done = json.loads(r['result']['content'][0]['text'])
    rec('done 时返回报告全文', '全部通过' in done.get('report', ''))
    rec('done 时带 summary', done.get('summary') == '6/6 通过')

    if os.path.exists(q.LOCK):
        os.remove(q.LOCK)
    rec('acquire_lock 首次成功', q.acquire_lock() is True)
    rec('acquire_lock 二次失败（互斥）', q.acquire_lock() is False)
    rec('lock_age_seconds 有值', q.lock_age_seconds() is not None)
    rec('release_lock 成功', q.release_lock() is True)
    rec('release_lock 二次不报错', q.release_lock() is False)

    print('\n=== E. 清理本测试产生的任务 ===')
    for x in (tid, t2['id']):
        p = q._task_path(x)
        if os.path.exists(p):
            os.remove(p)
        rp = q.report_path(x)
        if os.path.exists(rp):
            os.remove(rp)
    rec('测试任务已清理',
        not os.path.exists(q._task_path(tid)) and not os.path.exists(q._task_path(t2['id'])))

    total = len(results)
    passed = sum(1 for _, ok in results if ok)
    print('\n==================== RESULT ====================')
    print('  %d / %d passed' % (passed, total))
    for n, ok in results:
        if not ok:
            print('    FAILED: ' + n)
    print('================================================')
    return 0 if passed == total else 1


if __name__ == '__main__':
    sys.exit(main())
