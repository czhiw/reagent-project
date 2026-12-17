/**
 * 内置默认配置同步（每次启动前执行，幂等）
 *
 *  1. 把安装包内置的 skills（安装目录 skills\ 下）同步到用户技能目录
 *     %USERPROFILE%\.agents\skills\ （只补齐缺失的技能，不覆盖用户已修改的内容）
 *  2. 校验内置 Python 运行时可用（缺失时仅记录，不阻塞启动）
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';

const SELF = fileURLToPath(import.meta.url);
const ROOT = process.env.REAGENT_ROOT || path.resolve(path.dirname(SELF), '..');
const BUNDLED_SKILLS = path.join(ROOT, 'skills');
const AGENTS_DIR = path.join(os.homedir(), '.agents');
const USER_SKILLS = path.join(AGENTS_DIR, 'skills');
const PYTHON = path.join(ROOT, 'runtime', 'python', 'python.exe');

const log = [];

function copyDir(from, to) {
	fs.mkdirSync(to, { recursive: true });
	for (const entry of fs.readdirSync(from, { withFileTypes: true })) {
		const src = path.join(from, entry.name);
		const dst = path.join(to, entry.name);
		if (entry.isDirectory()) copyDir(src, dst);
		else if (entry.isFile()) fs.copyFileSync(src, dst);
	}
}

function syncSkills() {
	if (!fs.existsSync(BUNDLED_SKILLS)) return;
	const entries = fs.readdirSync(BUNDLED_SKILLS, { withFileTypes: true }).filter((e) => e.isDirectory());
	if (!entries.length) return;
	fs.mkdirSync(USER_SKILLS, { recursive: true });

	let added = 0;
	let kept = 0;
	for (const entry of entries) {
		const target = path.join(USER_SKILLS, entry.name);
		if (fs.existsSync(target)) {
			kept++;
			continue;
		}
		try {
			copyDir(path.join(BUNDLED_SKILLS, entry.name), target);
			added++;
		} catch (error) {
			log.push(`技能 ${entry.name} 安装失败：${error instanceof Error ? error.message : String(error)}`);
		}
	}
	if (added) log.push(`已安装 ${added} 个内置技能（共 ${entries.length} 个，保留已有 ${kept} 个）`);
}

function checkPython() {
	if (!fs.existsSync(PYTHON)) return;
	try {
		const out = execFileSync(PYTHON, ['-c', 'import docx,pptx,openpyxl,xlsxwriter,xlrd,htmldocx,pymupdf,pypdf,reportlab;print("ok")'], {
			encoding: 'utf8',
			timeout: 30000,
			windowsHide: true,
		});
		if (!out.includes('ok')) log.push('内置 Python 依赖自检未通过');
	} catch (error) {
		log.push('内置 Python 自检失败：' + (error instanceof Error ? error.message.split('\n')[0] : String(error)));
	}
}

function healMcpConfig() {
	const mcpPath = path.join(AGENTS_DIR, 'mcp', 'mcp.json');
	if (!fs.existsSync(mcpPath)) return;
	try {
		JSON.parse(fs.readFileSync(mcpPath, 'utf8'));
		return;
	} catch {
		try {
			fs.copyFileSync(mcpPath, mcpPath + '.bak-' + Date.now());
			fs.writeFileSync(mcpPath, JSON.stringify({ mcpServers: {} }, null, 2), 'utf8');
			log.push('MCP 配置文件不是合法 JSON，已备份并重置为空配置');
		} catch (error) {
			log.push('MCP 配置修复失败：' + (error instanceof Error ? error.message : String(error)));
		}
	}
}


/** 识别系统默认浏览器（供 Playwright MCP 使用），失败返回空串 */
function detectBrowser() {
	try {
		const out = execFileSync(process.execPath, [path.join(ROOT, 'bin', 'detect-browser.mjs')], {
			encoding: 'utf8',
			timeout: 15000,
			windowsHide: true,
		});
		return (out || '').trim();
	} catch {
		return '';
	}
}

/**
 * 把已有的 ~/.agents/mcp/mcp.json 里 Playwright 的 --browser chromium
 * 改成系统默认浏览器（只改这一处默认值，用户自己改过的不动）。
 */
function fixPlaywrightBrowser(browser) {
	if (!browser || browser === 'chromium') return;
	const mcpPath = path.join(AGENTS_DIR, 'mcp', 'mcp.json');
	if (!fs.existsSync(mcpPath)) return;
	let data;
	try {
		data = JSON.parse(fs.readFileSync(mcpPath, 'utf8'));
	} catch {
		return; // 坏 JSON 交给 healMcpConfig 处理
	}
	const pw = data && data.mcpServers && data.mcpServers.playwright;
	if (!pw || !Array.isArray(pw.args)) return;
	const i = pw.args.indexOf('--browser');
	if (i < 0 || pw.args[i + 1] !== 'chromium') return;
	pw.args[i + 1] = browser;
	try {
		fs.writeFileSync(mcpPath, JSON.stringify(data, null, 2), 'utf8');
		log.push('Playwright 浏览器已改为系统默认浏览器：' + browser);
	} catch (error) {
		log.push('Playwright 浏览器配置写入失败：' + (error instanceof Error ? error.message : String(error)));
	}
}

syncSkills();
healMcpConfig();
fixPlaywrightBrowser(detectBrowser());
checkPython();

if (log.length) {
	console.log('[defaults] ' + log.join(' | '));
	const dataDir = process.env.REAGENT_WEB_DATA_DIR;
	if (dataDir) {
		try {
			fs.mkdirSync(dataDir, { recursive: true });
			fs.appendFileSync(path.join(dataDir, 'defaults.log'), `[${new Date().toISOString()}] ${log.join(' | ')}\n`);
		} catch {}
	}
}
