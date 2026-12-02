# -*- coding: utf-8 -*-
"""把 demo 的侧栏项目树改成数据驱动（可展开/收起），工作空间页按所选项目渲染。"""

P = r'D:\code\48reagent-for-window\design\ui-demo.html'
s = open(P, encoding='utf8').read()
done = []

# ---------------------------------------------------------------- 1) 侧栏：换成树容器
start = s.find('\t\t<div class="sgroup">项目')
end = s.find('\t\t<div class="sfoot">')
assert start > 0 and end > start, (start, end)
s = s[:start] + '\t\t<div class="sgroup">项目<span><button class="add" title="新建项目" id="addProj">+</button></span></div>\n\t\t<div id="tree"></div>\n\n' + s[end:]
done.append('侧栏树容器')

# ---------------------------------------------------------------- 2) 工作空间：内容容器
ws_start = s.find('<div class="wrap">\n\t\t\t\t<div class="wrap-in">')
assert ws_start > 0
ws_inner_start = s.find('<div class="wrap-in">', ws_start) + len('<div class="wrap-in">')
ws_inner_end = s.find('</div>\n\t\t\t</div>\n\t\t</section>', ws_inner_start)
assert ws_inner_end > ws_inner_start
s = s[:ws_inner_start] + '\n\t\t\t\t\t<div id="wsBody"></div>\n\t\t\t\t' + s[ws_inner_end:]
done.append('工作空间容器')

# ---------------------------------------------------------------- 3) 对话页面包屑加 id
s = s.replace('<span class="p" data-go="workspace">市场部资料库</span>',
              '<span class="p" id="cbProj" data-go="workspace">市场部资料库</span>')
s = s.replace('<span class="cur">合同敏感信息脱敏</span>', '<span class="cur" id="cbConv">合同敏感信息脱敏</span>')
s = s.replace('<div class="botname">ReAgent · 市场部资料库</div>', '<div class="botname" id="botName">ReAgent · 市场部资料库</div>')
done.append('面包屑 id')

# ---------------------------------------------------------------- 4) JS：数据 + 渲染
anchor = "\t// 屏幕切换（无悬浮菜单"
JS = r"""	// ================= 演示数据（项目 → 对话 / 资料 / 规则） =================
	var ICON_CHAT = '<svg viewBox="0 0 24 24"><path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5H8l-4 3v-4.6A8.5 8.5 0 0 1 12.5 3 8.5 8.5 0 0 1 21 11.5z"/></svg>';
	var ICON_DIR = '<svg class="ico" viewBox="0 0 24 24"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>';
	var ICON_CARET = '<svg class="caret" viewBox="0 0 24 24"><path d="M9 6l6 6-6 6"/></svg>';
	var ICON_PLUS = '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>';

	var PROJECTS = [
		{
			id: 'mkt', name: '市场部资料库', model: '深度求索 · 极速版', created: '10 月 20 日',
			rules: '你是市场部助理。所有对外文案需符合品牌口径，不使用夸张表述；涉及价格与承诺时必须标注「以最终审批为准」；输出中文，重要结论先给一句话摘要。',
			convs: [
				{ t: '合同敏感信息脱敏', s: '已生成脱敏版 PDF', r: '刚刚' },
				{ t: '季度经营分析', s: '12 条消息', r: '昨天 16:20' },
				{ t: '竞品资料整理', s: '8 条消息', r: '10 月 28 日' }
			],
			files: [
				{ ext: 'PDF', c: '#e04f5f', t: '采购合同_2026Q3.pdf', s: '2.4 MB · 昨天加入' },
				{ ext: 'DOC', c: '#2b6cb0', t: '品牌手册_v3.docx', s: '8.1 MB · 10 月 26 日' },
				{ ext: 'XLS', c: '#0e8a54', t: '竞品价格表.xlsx', s: '640 KB · 10 月 24 日' },
				{ ext: 'MP3', c: '#b25e09', t: '客户访谈录音.mp3', s: '24 MB · 10 月 22 日' }
			]
		},
		{
			id: 'contract', name: '合同审查', model: '深度求索 · 极速版', created: '10 月 12 日',
			rules: '你是法务审查助理。逐条比对合同条款与公司标准模板，标出风险等级（高/中/低）并给出修改建议；不提供正式法律意见。',
			convs: [{ t: 'NDA 条款对比', s: '6 条消息', r: '昨天 09:12' }],
			files: [
				{ ext: 'PDF', c: '#e04f5f', t: 'NDA_模板_2026.pdf', s: '1.1 MB · 10 月 12 日' },
				{ ext: 'DOC', c: '#2b6cb0', t: '供应商框架协议.docx', s: '3.6 MB · 10 月 15 日' }
			]
		},
		{
			id: 'data', name: '数据分析', model: '深度求索 · 极速版', created: '10 月 8 日',
			rules: '你是数据分析助理。输出结论前先说明口径与数据来源；金额统一保留两位小数；图表用文字描述替代。',
			convs: [
				{ t: 'Q3 销售下滑归因', s: '14 条消息', r: '10 月 29 日' },
				{ t: '渠道成本对比', s: '9 条消息', r: '10 月 26 日' }
			],
			files: [
				{ ext: 'XLS', c: '#0e8a54', t: 'Q1-Q3_销售明细.xlsx', s: '6.2 MB · 10 月 9 日' },
				{ ext: 'CSV', c: '#526175', t: '渠道投放成本.csv', s: '820 KB · 10 月 9 日' }
			]
		}
	];

	var active = { project: PROJECTS[0], conv: PROJECTS[0].convs[0] };
	var opened = { mkt: true };

	function esc(t) {
		return String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
	}

	// 侧栏项目树
	function renderTree() {
		var html = PROJECTS.map(function (p) {
			var isOpen = !!opened[p.id];
			var isActive = active.project && active.project.id === p.id && isOpen;
			return '<button class="proj' + (isOpen ? ' open' : '') + (isActive ? ' on' : '') +
				'" data-project="' + p.id + '">' + ICON_CARET + ICON_DIR +
				'<span>' + esc(p.name) + '</span><span class="cnt">' + p.convs.length + '</span></button>' +
				(isOpen ? '<div class="tasks">' + p.convs.map(function (c, i) {
					var on = isActive && active.conv === c;
					return '<button class="task' + (on ? ' on' : '') + '" data-project="' + p.id + '" data-conv="' + i + '">' +
						ICON_CHAT + esc(c.t) + '</button>';
				}).join('') +
				'<button class="task new" data-newconv="' + p.id + '">' + ICON_PLUS + '新建对话</button></div>' : '');
		}).join('');
		document.getElementById('tree').innerHTML = html;
		bindTree();
	}

	function bindTree() {
		document.querySelectorAll('#tree .proj').forEach(function (b) {
			b.addEventListener('click', function (e) {
				e.stopPropagation();
				var id = b.dataset.project;
				var p = PROJECTS.filter(function (x) { return x.id === id; })[0];
				if (!p) return;
				if (opened[id] && active.project && active.project.id === id && document.querySelector('.screen.on').dataset.screen === 'workspace') {
					opened[id] = false;           // 再点一次收起
					renderTree();
					return;
				}
				opened[id] = true;
				openProject(p);
			});
		});
		document.querySelectorAll('#tree .task:not(.new)').forEach(function (b) {
			b.addEventListener('click', function (e) {
				e.stopPropagation();
				var p = PROJECTS.filter(function (x) { return x.id === b.dataset.project; })[0];
				openConv(p, p.convs[Number(b.dataset.conv)]);
			});
		});
		document.querySelectorAll('#tree .task.new').forEach(function (b) {
			b.addEventListener('click', function (e) {
				e.stopPropagation();
				var p = PROJECTS.filter(function (x) { return x.id === b.dataset.newconv; })[0];
				openConv(p, null);
			});
		});
	}

	function openProject(p) {
		active.project = p;
		active.conv = p.convs[0] || null;
		opened[p.id] = true;
		renderTree();
		renderWorkspace(p);
		showScreen('workspace');
	}

	function openConv(p, c) {
		active.project = p;
		active.conv = c;
		opened[p.id] = true;
		renderTree();
		var cp = document.getElementById('cbProj');
		var cc = document.getElementById('cbConv');
		var bn = document.getElementById('botName');
		if (cp) cp.textContent = p.name;
		if (cc) cc.textContent = c ? c.t : '新对话';
		if (bn) bn.textContent = 'ReAgent · ' + p.name;
		showScreen('chat');
	}

	// 工作空间内容
	function renderWorkspace(p) {
		var convs = p.convs.map(function (c) {
			return '<div class="wrow" data-wsconv>' +
				'<div class="av">' + ICON_CHAT + '</div>' +
				'<div style="min-width:0"><div class="t">' + esc(c.t) + '</div><div class="s">' + esc(c.s) + '</div></div>' +
				'<div class="r">' + esc(c.r) + '</div></div>';
		}).join('');
		var files = p.files.map(function (f) {
			return '<div class="frow2"><div class="fico2" style="color:' + f.c + '">' + f.ext + '</div>' +
				'<div style="min-width:0"><div class="t">' + esc(f.t) + '</div><div class="s">' + esc(f.s) + '</div></div></div>';
		}).join('');

		document.getElementById('wsBody').innerHTML =
			'<div class="whead">' +
				'<div class="ico">' + ICON_DIR.replace('class="ico" ', '') + '</div>' +
				'<div><h2 class="wtitle">' + esc(p.name) + '</h2>' +
				'<div class="wmeta"><span>' + p.convs.length + ' 个对话</span><i></i><span>' + p.files.length + ' 份资料</span><i></i>' +
				'<span>默认模型：' + esc(p.model) + '</span><i></i><span>创建于 ' + esc(p.created) + '</span></div></div>' +
				'<div class="wacts"><button class="ghost" data-wsnew>新建对话</button><button class="ghost">项目设置</button></div>' +
			'</div>' +
			'<div class="wgrid">' +
				'<div class="wcard"><div class="wcard-h"><b>最近对话</b><span class="n">' + p.convs.length + '</span><span class="more" data-wsconv>查看全部</span></div>' +
				'<div class="wlist">' + convs +
				'<div class="wrow newrow" data-wsnew><div class="av">' + ICON_PLUS + '</div><div class="t">新建对话</div></div></div></div>' +
				'<div class="wcard"><div class="wcard-h"><b>项目资料</b><span class="n">' + p.files.length + '</span></div>' +
				'<div class="wlist">' + files + '</div>' +
				'<div class="upload"><svg viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 9l5-5 5 5M12 4v12"/></svg>上传资料或拖入文件夹</div></div>' +
			'</div>' +
			'<div class="wcard"><div class="wcard-h"><b>项目规则</b><span class="n">每次对话自动带上</span><span class="more">编辑</span></div>' +
			'<div class="rules"><div class="lbl">设定这个项目的角色、口径与输出格式</div><p>' + esc(p.rules) + '</p></div></div>' +
			'<div class="quick"><input placeholder="在这个项目里开始新的对话…" /><button class="send" data-wsnew>' +
			'<svg viewBox="0 0 24 24"><path d="M12 19V5M5 12l7-7 7 7"/></svg></button></div>';

		document.querySelectorAll('#wsBody [data-wsnew]').forEach(function (b) {
			b.addEventListener('click', function () { openConv(active.project, null); });
		});
		document.querySelectorAll('#wsBody [data-wsconv]').forEach(function (b) {
			b.addEventListener('click', function () { openConv(active.project, active.project.convs[0]); });
		});
	}

"""
if 'var PROJECTS = [' not in s:
    s = s.replace(anchor, JS + anchor, 1)
    done.append('数据与渲染')

# ---------------------------------------------------------------- 5) 初始化时渲染树
s = s.replace("""	applyHash();
	window.addEventListener('hashchange', applyHash);""",
"""	renderTree();
	renderWorkspace(active.project);
	applyHash();
	window.addEventListener('hashchange', applyHash);""")

open(P, 'w', encoding='utf8').write(s)
print('done:', '、'.join(done))
