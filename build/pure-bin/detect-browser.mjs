/**
 * 识别 Windows 默认浏览器，输出 Playwright MCP 可用的 --browser 值。
 *
 * 输出（stdout，单行）: chrome | msedge | firefox | chromium
 *
 * 说明：
 *  - 读取 HKCU\...\UrlAssociations\http\UserChoice 的 ProgId（默认浏览器）
 *  - 映射成 Playwright 支持的浏览器；chrome / msedge / firefox 使用系统已安装的浏览器，
 *    不需要额外下载 Playwright 自带的 chromium（客户机上通常没有）
 *  - 映射结果会校验对应 exe 是否真的存在，不存在则回退：msedge（Win10/11 必装）→ chromium
 */
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';

const BS = String.fromCharCode(92);

function regQuery(key, value) {
	try {
		const out = execFileSync('reg.exe', ['query', key, '/v', value], {
			encoding: 'utf8',
			windowsHide: true,
			timeout: 5000,
		});
		const m = out.match(new RegExp(value + '\\s+REG_SZ\\s+([^\\r\\n]+)', 'i'));
		return m ? m[1].trim() : '';
	} catch {
		return '';
	}
}

function defaultProgId() {
	const base = 'HKCU' + BS + 'Software' + BS + 'Microsoft' + BS + 'Windows' + BS + 'Shell' + BS + 'Associations' + BS + 'UrlAssociations';
	for (const scheme of ['http', 'https']) {
		const id = regQuery(base + BS + scheme + BS + 'UserChoice', 'ProgId');
		if (id) return id;
	}
	// 兜底：.html 文件关联
	return regQuery(
		'HKCU' + BS + 'Software' + BS + 'Microsoft' + BS + 'Windows' + BS + 'CurrentVersion' + BS + 'Explorer' + BS + 'FileExts' + BS + '.html' + BS + 'UserChoice',
		'ProgId',
	);
}

function fileExists(p) {
	try {
		return !!p && fs.existsSync(p);
	} catch {
		return false;
	}
}

function programFiles() {
	return [process.env['ProgramFiles'] || 'C:' + BS + 'Program Files', process.env['ProgramFiles(x86)'] || 'C:' + BS + 'Program Files (x86)'];
}

function localAppData() {
	return process.env['LOCALAPPDATA'] || '';
}

const INSTALLED = {
	msedge: () => programFiles().map((p) => path.join(p, 'Microsoft', 'Edge', 'Application', 'msedge.exe')).some(fileExists),
	chrome: () =>
		programFiles()
			.map((p) => path.join(p, 'Google', 'Chrome', 'Application', 'chrome.exe'))
			.concat([path.join(localAppData(), 'Google', 'Chrome', 'Application', 'chrome.exe')])
			.some(fileExists),
	firefox: () => programFiles().map((p) => path.join(p, 'Mozilla Firefox', 'firefox.exe')).some(fileExists),
};

// ProgId → Playwright browser
function mapProgId(progId) {
	const id = (progId || '').toLowerCase();
	if (!id) return '';
	if (id.includes('msedge') || id.includes('appxq0fevzme2pys62n3e0fbqa7peapykr8v') || id.includes('edge')) return 'msedge';
	if (id.includes('chrome')) return 'chrome';
	if (id.includes('firefox')) return 'firefox';
	// 其它 Chromium 内核浏览器（Brave / 360 / QQ / 搜狗 等）Playwright 不支持直连，
	// 交给调用方回退（优先 chrome，其次 msedge）
	if (id.includes('brave') || id.includes('360') || id.includes('qqbrowser') || id.includes('sogou') || id.includes('opera')) return 'chromium-family';
	return '';
}

function pick() {
	const progId = defaultProgId();
	let mapped = mapProgId(progId);

	// Chromium 内核的第三方浏览器：优先用系统里的 Chrome，其次 Edge
	if (mapped === 'chromium-family') mapped = INSTALLED.chrome() ? 'chrome' : 'msedge';

	// 校验是否真的装了，没装就回退
	if (mapped && INSTALLED[mapped] && INSTALLED[mapped]()) return mapped;

	// 回退顺序：Edge（Windows 自带）→ Chrome → Firefox → Playwright 自带 chromium
	if (INSTALLED.msedge()) return 'msedge';
	if (INSTALLED.chrome()) return 'chrome';
	if (INSTALLED.firefox()) return 'firefox';
	return 'chromium';
}

const result = pick();
process.stdout.write(result);
if (process.env.REAGENT_BROWSER_DEBUG) {
	process.stderr.write(`[detect-browser] progId=${defaultProgId() || '(none)'} -> ${result}\n`);
}
