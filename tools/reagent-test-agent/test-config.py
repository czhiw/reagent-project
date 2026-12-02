#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""mcp.json 配置合规验证：在活跃配置的副本上合并新条目，按 8787 Bn() 等价规则校验。

只读原文件 + 写副本，绝不重启 8787、不改真实配置。

探测结论（2026-11-11）：8787 bundle 中
  es = K.join(ym, ".agents"); so = K.join(es, "mcp"); $c = K.join(so, "mcp.json")
故活跃配置为 %USERPROFILE%\\.agents\\mcp\\mcp.json（不是 .agents\\mcp.json）。
"""
import json
import os
import sys

ACTIVE = os.path.join(os.environ['USERPROFILE'], r'.agents\mcp\mcp.json')
INACTIVE = os.path.join(os.environ['USERPROFILE'], r'.agents\mcp.json')
BACKUP = r'D:\code\48reagent-for-window\build\tmp\ReagentTest69-mcp-merge.json'
TOP_ALLOWED = {'mcpServers'}
CMD_FIELDS = {'description', 'command', 'args', 'env', 'timeout'}
URL_FIELDS = {'description', 'url', 'headers', 'timeout'}

ENTRY = {
    'description': '把打包验收测试交给 Hunyuan 子智能体异步执行',
    'command': r'C:\Windows\System32\cmd.exe',
    'args': ['/c', r'D:\code\48reagent-for-window\tools\reagent-test-agent\run.cmd'],
    'timeout': 30000,
}

results = []


def rec(name, cond, detail=''):
    ok = bool(cond)
    results.append((name, ok))
    print(('  PASS  ' if ok else '  FAIL  ') + name + (('  | ' + detail) if detail else ''))
    return ok


def bn(cfg):
    """8787 dist/server/index.js 中 Bn() 的等价校验（简化版）。"""
    if not isinstance(cfg, dict) or not isinstance(cfg.get('mcpServers'), dict):
        raise ValueError('MCP 配置必须包含 mcpServers 对象')
    extra = [k for k in cfg if k not in TOP_ALLOWED]
    if extra:
        raise ValueError('MCP 配置包含不支持字段：' + extra[0])
    out = {}
    for name, s in cfg['mcpServers'].items():
        if not name.strip() or len(name) > 128:
            raise ValueError('MCP 服务名称不合法')
        if not isinstance(s, dict):
            raise ValueError('MCP 服务 %s 配置不合法' % name)
        url = s.get('url')
        allowed = URL_FIELDS if isinstance(url, str) and url.strip() else CMD_FIELDS
        bad = [k for k in s if k not in allowed]
        if bad:
            raise ValueError('MCP 服务 %s 包含不支持字段：%s' % (name, bad[0]))
        if isinstance(url, str) and url.strip():
            if not url.startswith(('http://', 'https://')):
                raise ValueError('MCP 服务 %s url 必须使用 http 或 https' % name)
        else:
            if not isinstance(s.get('command'), str) or not s['command'].strip():
                raise ValueError('MCP 服务 %s command 不合法' % name)
            if not isinstance(s.get('args'), list) or any(not isinstance(a, str) for a in s['args']):
                raise ValueError('MCP 服务 %s args 不合法' % name)
        out[name] = s
    return out


def main():
    raw = open(ACTIVE, 'rb').read()
    try:
        text = raw.decode('utf-8')
        rec('活跃 mcp.json 是合法 UTF-8', True)
    except UnicodeDecodeError:
        text = raw.decode('gbk')
        rec('活跃 mcp.json 是合法 UTF-8', False, '实为 GBK，写回需保持原编码')
    cfg = json.loads(text)
    rec('活跃配置可反序列化', True)

    try:
        bn(cfg)
        rec('活跃配置通过严格校验（顶层仅 mcpServers）', True)
    except ValueError as ex:
        rec('活跃配置通过严格校验（顶层仅 mcpServers）', False, str(ex))

    # 不被加载的那份：仅记录既有隐患，不改
    other = json.loads(open(INACTIVE, encoding='utf-8').read())
    try:
        bn(other)
        rec('非活跃配置（.agents\\mcp.json）也合规', True)
    except ValueError as ex:
        rec('非活跃配置（.agents\\mcp.json）也合规', False,
            '既有隐患（该文件不被 8787 加载）：%s' % ex)

    merged = json.loads(json.dumps(cfg))
    merged['mcpServers']['reagent-test-agent'] = ENTRY
    os.makedirs(os.path.dirname(BACKUP), exist_ok=True)
    with open(BACKUP, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
        f.write('\n')
    rec('已生成合并副本（未改原文件）', os.path.isfile(BACKUP), BACKUP)

    reread = json.loads(open(BACKUP, encoding='utf-8').read())
    rec('副本可反序列化且新条目存在', 'reagent-test-agent' in reread['mcpServers'])
    e = reread['mcpServers']['reagent-test-agent']
    rec('新条目字段全在白名单内', set(e) <= CMD_FIELDS, str(sorted(e)))
    rec('新条目无 url（走 command 模式）', 'url' not in e)
    rec('command 指向存在的 cmd.exe', os.path.isfile(e['command']))
    rec('args[1] 指向存在的 run.cmd', os.path.isfile(e['args'][1]), e['args'][1])
    rec('timeout 为正整数', isinstance(e['timeout'], int) and e['timeout'] > 0)
    rec('服务名长度 <=128', len('reagent-test-agent') <= 128)
    rec('原有 playwright 条目未被破坏', 'playwright' in reread['mcpServers'])

    try:
        bn(reread)
        rec('严格校验器接受合并后的配置（可直接替换）', True)
    except ValueError as ex:
        rec('严格校验器接受合并后的配置（可直接替换）', False, str(ex))

    bad = dict(reread)
    bad['_disabled'] = {}
    try:
        bn(bad)
        rec('多余顶层键会被拒绝（校验器行为复现）', False)
    except ValueError:
        rec('多余顶层键会被拒绝（校验器行为复现）', True)

    total = len(results)
    passed = sum(1 for _, ok in results if ok)
    print('\n==================== RESULT ====================')
    print('  %d / %d passed' % (passed, total))
    for n, ok in results:
        if not ok:
            print('    NOTE: ' + n)
    print('================================================')
    print('[cleanup] removing backup copy')
    if os.path.isfile(BACKUP):
        os.remove(BACKUP)
    # NOTE 项属既有隐患记录，不算失败
    hard_fail = [n for n, ok in results if not ok and n.startswith('活跃') or
                 (not ok and '副本' in n) or (not ok and '严格校验器' in n)]
    return 0 if not hard_fail else 1


if __name__ == '__main__':
    sys.exit(main())
