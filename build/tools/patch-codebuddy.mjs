/**
 * 对内置模型服务（CodeBuddy2API 1.6.x）的前端做定制（构建期执行）
 *  1. 登录页提示默认密码 admin123
 *  2. 新增「积分用量」页面（内嵌 WorkBuddy 用量页面）
 *  3. 界面文案去品牌化（CodeBuddy2API / CodeBuddy → 模型服务）
 */
import fs from 'node:fs';
import path from 'node:path';

const codebuddyDir = path.resolve(process.argv[2] || 'stage/codebuddy');
const adminHtml = path.join(codebuddyDir, 'frontend', 'admin.html');

if (!fs.existsSync(adminHtml)) {
	console.log('  [codebuddy] 未找到 frontend/admin.html，跳过');
	process.exit(0);
}

let html = fs.readFileSync(adminHtml, 'utf8');
const changes = [];

/* ---------------------------------------------------- 1. 默认密码提示 */
const PW_MARK = 'data-reagent-default-password';
if (!html.includes(PW_MARK)) {
	const subtitle = /(<div class="login-subtitle">\s*请输入管理密码以访问控制面板\s*<\/div>)/;
	if (subtitle.test(html)) {
		html = html.replace(
			subtitle,
			`$1
            <div ${PW_MARK} style="margin:-0.25rem 0 1rem;font-size:0.82rem;line-height:1.6;color:#6b7280;text-align:center;">
                默认密码：<b style="color:#2c5282;">admin123</b>
            </div>`,
		);
		html = html.replace('placeholder="请输入密码"', 'placeholder="请输入密码（默认 admin123）"');
		changes.push('默认密码提示');
	}
}

/* ------------------------------------------------ 2. 积分与用量页面 */
const USAGE_MARK = 'data-reagent-usage-page';
const USAGE_URL = 'https://www.workbuddy.cn/profile/plans-usage';

if (!html.includes(USAGE_MARK)) {
	// 2.1 导航标签（放在 API 密钥 之前）
	const navAnchor = '                <button class="nav-tab" onclick="showTab(\'api-keys\')">';
	if (html.includes(navAnchor)) {
		html = html.replace(
			navAnchor,
			`                <button class="nav-tab" onclick="showTab('usage')" ${USAGE_MARK}>
                    <i class="fas fa-coins"></i> 积分用量
                </button>
` + navAnchor,
		);
	}

	// 2.2 面板内容（放在「设置」面板之前）
	const panelAnchor = '            <div id="settings" class="tab-panel">';
	if (html.includes(panelAnchor)) {
		const panel = `            <!-- 积分与用量（内嵌 WorkBuddy 用量页面） -->
            <div id="usage" class="tab-panel" ${USAGE_MARK}>
                <div class="card" style="padding: 1.25rem;">
                    <div style="display:flex;align-items:center;justify-content:space-between;gap:1rem;flex-wrap:wrap;margin-bottom:.9rem;">
                        <div>
                            <h2 style="margin:0 0 .35rem;font-size:1.1rem;">
                                <i class="fas fa-coins"></i> 积分与用量
                            </h2>
                            <p style="margin:0;font-size:.85rem;color:var(--secondary-color);line-height:1.7;">
                                下方为 WorkBuddy 账号的套餐余量与用量明细。
                                如果显示登录页，请先在该页面登录你自己的账号。
                            </p>
                        </div>
                        <div style="display:flex;gap:.5rem;flex-wrap:wrap;">
                            <button class="btn btn-secondary" type="button" onclick="reloadUsage()">
                                <i class="fas fa-sync-alt"></i> 刷新
                            </button>
                            <button class="btn btn-primary" type="button" onclick="openUsageExternal()">
                                <i class="fas fa-external-link-alt"></i> 在新窗口打开
                            </button>
                        </div>
                    </div>
                    <iframe
                        id="usageFrame"
                        title="积分与用量"
                        src="about:blank"
                        referrerpolicy="no-referrer"
                        style="width:100%;height:calc(100vh - 280px);min-height:520px;border:1px solid var(--border-color,#e5e7eb);border-radius:10px;background:#fff;">
                    </iframe>
                </div>
            </div>

`;
		html = html.replace(panelAnchor, panel + panelAnchor);
	}

	// 2.3 showTab 分支（1.6.x 结构：upstreams 分支前插入）
	const tabAnchor = "            } else if (tabId === 'upstreams') {";
	if (html.includes(tabAnchor)) {
		html = html.replace(
			tabAnchor,
			`            } else if (tabId === 'usage') {
                loadUsage();
` + tabAnchor,
		);
	}

	// 2.4 相关函数
	const fnAnchor = '        // 通知系统';
	if (html.includes(fnAnchor)) {
		const fns = `        // ===== 积分与用量页面（ReAgent 定制） =====
        const USAGE_PAGE_URL = '${USAGE_URL}';
        let usageLoaded = false;

        function loadUsage(force) {
            const frame = document.getElementById('usageFrame');
            if (!frame) return;
            if (usageLoaded && !force) return;
            frame.src = USAGE_PAGE_URL + (USAGE_PAGE_URL.indexOf('?') >= 0 ? '&' : '?') + '_t=' + Date.now();
            usageLoaded = true;
        }

        function reloadUsage() {
            loadUsage(true);
            showNotification('正在刷新积分与用量…', 'info');
        }

        function openUsageExternal() {
            window.open(USAGE_PAGE_URL, '_blank');
        }

`;
		html = html.replace(fnAnchor, fns + fnAnchor, 1);
	}

	changes.push('积分用量页面');
}

/* ------------------------------------------------ 3. 去品牌化 */
const BRAND_MARK = 'data-reagent-rebranded';
if (!html.includes(BRAND_MARK)) {
	const pairs = [
		['<title>CodeBuddy2API 管理控制面板</title>', '<title>模型管理面板</title>'],
		['CodeBuddy2API 管理面板', '模型管理面板'],
		['CodeBuddy2API', '模型服务'],
		['CodeBuddy OAuth2认证流程', '模型认证流程'],
		['CodeBuddy账号登录', '模型账号登录'],
		['CodeBuddy 账号登录', '模型账号登录'],
		['CodeBuddy Bearer Token', '模型 Bearer Token'],
		['WorkBuddy / CodeBuddy 账号', 'WorkBuddy 账号'],
		['CodeBuddy 手动认证步骤', '模型手动认证步骤'],
		['从CodeBuddy获取的Bearer Token', '从模型服务获取的 Bearer Token'],
		['打开 CodeBuddy', '打开认证页面'],
		['打开CodeBuddy', '打开认证页面'],
		['CodeBuddy', '模型服务'],
	];
	for (const [from, to] of pairs) html = html.split(from).join(to);
	html = html.replace('<body', '<body ' + BRAND_MARK + '="1"');
	changes.push('界面文案去品牌化');
}

if (changes.length) {
	fs.writeFileSync(adminHtml, html);
	console.log('  [codebuddy] 已定制管理面板：' + changes.join('、'));
} else {
	console.log('  [codebuddy] 管理面板定制已存在，跳过');
}
