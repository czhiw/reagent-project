#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""MCP stdio server：8787 工作台调用后立即执行打包验收并同步返回报告。

JSON-RPC 2.0 over newline-delimited JSON (MCP stdio transport)，纯标准库。
只实现 initialize / ping / tools/list / tools/call，无第三方依赖。

v0.2.0（2026-11-11）：去掉定时任务桥，改为**同步执行**。
submit_test 直接调用 worker.run_task() 跑完测试并返回 Markdown 报告全文；
不依赖任何外部唤醒、不调用 LLM、不运行安装/卸载程序。
get_result / list_tests 保留用于查历史。
"""
import json
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import queue as q
import worker as w

PROTOCOL_VERSION = '2024-11-05'
SERVER_INFO = {'name': 'reagent-test-agent', 'version': '0.2.0'}

TOOLS = [
    {
        'name': 'submit_test',
        'description': '立即执行 ReAgent 安装包验收测试并同步返回 Markdown 报告全文。'
                       'scope=static 约数秒；scope=isolated/both 会跑隔离目录测试（约 1-2 分钟）。'
                       '不运行任何安装/卸载程序。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'version': {'type': 'string', 'description': '安装包版本，如 0.6.9'},
                'scope': {'type': 'string', 'enum': list(q.VALID_SCOPES),
                          'description': 'static=静态校验 / isolated=隔离目录测试 / both=两者'},
                'notes': {'type': 'string', 'description': '可选备注，最多 2000 字'},
            },
            'required': ['version', 'scope'],
            'additionalProperties': False,
        },
    },
    {
        'name': 'get_result',
        'description': '按 id 查询验收任务状态；done 时返回 Markdown 报告全文。可反复调用。',
        'inputSchema': {
            'type': 'object',
            'properties': {'id': {'type': 'string', 'description': 'submit_test 返回的任务 id'}},
            'required': ['id'],
            'additionalProperties': False,
        },
    },
    {
        'name': 'list_tests',
        'description': '列出最近的验收任务（id / 版本 / 状态 / 时间），用于对账。',
        'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
]


def _ok(req_id, result):
    return {'jsonrpc': '2.0', 'id': req_id, 'result': result}


def _err(req_id, code, message, data=None):
    e = {'code': code, 'message': message}
    if data is not None:
        e['data'] = data
    return {'jsonrpc': '2.0', 'id': req_id, 'error': e}


def _text(s):
    return {'content': [{'type': 'text', 'text': s}], 'isError': False}


def _error_text(s):
    return {'content': [{'type': 'text', 'text': s}], 'isError': True}


def _validate_args(name, args):
    """按 schema 做最小校验，避免 server 因畸形入参崩溃。"""
    if not isinstance(args, dict):
        raise q.QueueError('arguments must be an object')
    spec = next((t for t in TOOLS if t['name'] == name), None)
    if spec is None:
        raise q.QueueError('unknown tool: ' + str(name))
    schema = spec['inputSchema']
    allowed = set(schema['properties'].keys())
    for k in args:
        if k not in allowed:
            raise q.QueueError('unexpected argument: ' + k)
    for k in schema.get('required', []):
        if k not in args:
            raise q.QueueError('missing required argument: ' + k)
    for k, v in args.items():
        p = schema['properties'][k]
        if p['type'] == 'string' and not isinstance(v, str):
            raise q.QueueError('%s must be a string' % k)
        if 'enum' in p and v not in p['enum']:
            raise q.QueueError('%s must be one of %s' % (k, ', '.join(p['enum'])))
    return args


def _handle_initialize(params):
    return {
        'protocolVersion': PROTOCOL_VERSION,
        'capabilities': {'tools': {'listChanged': False}},
        'serverInfo': SERVER_INFO,
    }


def _tool_submit(args):
    """同步执行：登记 → 立即跑测试 → 直接返回报告全文。"""
    t = q.submit(args['version'], args['scope'], args.get('notes', ''))
    report, passed, total, error = w.run_task(t)
    if error:
        # 任务已登记且状态为 failed，仍返回结构化错误 + id 便于排查
        return _error_text(json.dumps({
            'id': t['id'], 'state': 'failed',
            'version': t['version'], 'scope': t['scope'],
            'error': error,
            'message': '验收执行失败，详情可用 get_result 传 id 查看。',
        }, ensure_ascii=False, indent=2))
    out = {
        'id': t['id'], 'state': 'done',
        'version': t['version'], 'scope': t['scope'],
        'summary': '%d/%d 通过' % (passed, total),
        'passed': passed, 'total': total,
        'allPassed': passed == total,
        'report': report,
        'message': '验收已同步完成，报告全文见 report 字段；也可用 get_result 传 id 复查。',
    }
    # 有未通过项时标 isError，让 8787 侧一眼看到
    return (_text if passed == total else _error_text)(
        json.dumps(out, ensure_ascii=False, indent=2))


def _tool_get_result(args):
    task_id = args['id']
    t = q.get(task_id)
    if t is None:
        return _error_text('任务不存在或文件损坏：' + str(task_id))
    state = t.get('state')
    out = {
        'id': task_id,
        'state': state,
        'version': t.get('version'),
        'scope': t.get('scope'),
        'createdAt': t.get('createdAt'),
        'claimedAt': t.get('claimedAt'),
        'finishedAt': t.get('finishedAt'),
        'summary': t.get('summary'),
        'error': t.get('error'),
    }
    if state == 'done':
        report = q.read_report(task_id)
        out['report'] = report if report is not None else '(报告文件缺失)'
    elif state == 'pending':
        out['message'] = '历史遗留的 pending 任务（v0.2.0 起 submit_test 同步执行，不再产生 pending）'
    elif state == 'running':
        out['message'] = '测试正在执行（正常情况下同步调用会阻塞到完成）'
    elif state in ('failed', 'timeout'):
        out['message'] = '验收失败，见 error 字段'
    return _text(json.dumps(out, ensure_ascii=False, indent=2))


def _tool_list(args):
    tasks = q.list_tasks(limit=20)
    rows = [{
        'id': t.get('id'),
        'version': t.get('version'),
        'scope': t.get('scope'),
        'state': t.get('state'),
        'createdAt': t.get('createdAt'),
        'finishedAt': t.get('finishedAt'),
    } for t in tasks]
    return _text(json.dumps({'count': len(rows), 'tasks': rows},
                            ensure_ascii=False, indent=2))


TOOL_HANDLERS = {
    'submit_test': _tool_submit,
    'get_result': _tool_get_result,
    'list_tests': _tool_list,
}


def handle(req):
    """处理单条 JSON-RPC 请求，返回响应 dict（或 None 表示 notification 不回复）。"""
    if not isinstance(req, dict):
        return _err(None, -32600, 'Invalid Request')
    req_id = req.get('id')
    method = req.get('method')
    params = req.get('params') or {}
    if req.get('jsonrpc') != '2.0':
        return _err(req_id, -32600, 'Invalid Request: jsonrpc must be 2.0')

    # notification（如 initialized）不回复
    if 'id' not in req:
        return None

    if method == 'initialize':
        return _ok(req_id, _handle_initialize(params))
    if method == 'ping':
        return _ok(req_id, {})
    if method == 'tools/list':
        return _ok(req_id, {'tools': TOOLS})
    if method == 'tools/call':
        name = params.get('name')
        args = params.get('arguments') or {}
        try:
            args = _validate_args(name, args)
            result = TOOL_HANDLERS[name](args)
        except q.QueueError as ex:
            result = _error_text('参数错误：' + str(ex))
        except Exception:                                  # 永不因异常崩掉 MCP 进程
            result = _error_text('内部错误：' + traceback.format_exc(limit=3))
        return _ok(req_id, result)
    if method == 'resources/list':
        return _ok(req_id, {'resources': []})
    if method == 'prompts/list':
        return _ok(req_id, {'prompts': []})
    return _err(req_id, -32601, 'Method not found: ' + str(method))


def main():
    # Windows 下强制二进制 stdin/stdout，避免 CRLF / 编码转换破坏 JSON 帧
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', newline='\n', errors='replace')
    if hasattr(sys.stdin, 'reconfigure'):
        sys.stdin.reconfigure(encoding='utf-8', newline='\n', errors='replace')
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            sys.stdout.write(json.dumps(_err(None, -32700, 'Parse error')) + '\n')
            sys.stdout.flush()
            continue
        resp = handle(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + '\n')
            sys.stdout.flush()
    return 0


if __name__ == '__main__':
    sys.exit(main())
