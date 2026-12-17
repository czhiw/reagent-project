/**
 * ReAgent 本地引导服务（自动配置内置模型服务）
 *
 * 职责：
 *   1. 确保内置模型服务已启动（端口 8001，仅监听 127.0.0.1）
 *   2. 调 /codebuddy/auth/start 生成模型认证链接并在浏览器中打开
 *   3. 轮询 /codebuddy/auth/poll，直到用户完成模型账号登录
 *   4. 调 /api/keys 自动生成 API 密钥
 *   5. 登录 ReAgent，以「模型平台」方式写入模型配置：内置模型服务 + 本地地址 + 密钥 →
 *      拉取模型 → 全部勾选保存 → 默认模型 deepseek-v4.1-flash
 *
 * 仅供本机 127.0.0.1 调用（由授权引导页经主服务代理访问）。
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import https from 'node:https';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { spawn } from 'node:child_process';
import { configureModelPlatform } from './model-platform.mjs';

const SELF = fileURLToPath(import.meta.url);
const ROOT = process.env.REAGENT_ROOT || path.resolve(path.dirname(SELF), '..');
const DATA_DIR = process.env.REAGENT_WEB_DATA_DIR || path.join(process.env.LOCALAPPDATA || os.tmpdir(), 'Reagent', 'data');
const CODEBUDDY_DIR = process.env.CODEBUDDY_DIR || path.join(ROOT, 'codebuddy');
const CODEBUDDY_PORT = Number(process.env.CODEBUDDY_PORT || 8001);
const WEB_PORT = Number(process.env.WEB_PORT || 8787);
const ONBOARD_PORT = Number(process.env.ONBOARD_PORT || 8799);
const CB = `http://127.0.0.1:${CODEBUDDY_PORT}`;
const APP = `https://127.0.0.1:${WEB_PORT}`;

const MODEL_NAME = 'deepseek-v4.1-flash';
// 自动配置的模型平台（等同手动「新增 → 模型平台」：名称 + API 地址 + API Key → 拉取模型 → 全选保存）
const PLATFORM_NAME = '内置模型服务';
const PLATFORM_BASE = `${CB}/codebuddy/v1`;
const PREFERRED_MODEL = 'deepseek-v4.1-flash';
const KEY_NAME = 'reagent-auto';

const log = [];
let state = { done: false, error: null, authUrl: '', running: false, step: 'idle', needCredentials: false, skipped: false };
let credentials = { username: '', password: '' };
function note(text, kind = 'wait') {
	log.push({ text, kind, at: new Date().toISOString() });
	if (log.length > 200) log.shift();
}

/* ------------------------------------------------------------------ HTTP */
function request(url, { method = 'GET', headers = {}, body, timeout = 15000, insecure = false } = {}) {
	return new Promise((resolve, reject) => {
		const isHttps = url.startsWith('https:');
		const mod = isHttps ? https : http;
		const req = mod.request(url, { method, headers, rejectUnauthorized: !insecure, timeout }, (res) => {
			const chunks = [];
			res.on('data', (c) => chunks.push(c));
			res.on('end', () => {
				const text = Buffer.concat(chunks).toString('utf8');
				let data = null;
				try {
					data = text ? JSON.parse(text) : null;
				} catch {
					data = text;
				}
				resolve({ status: res.statusCode || 0, headers: res.headers, data, text });
			});
		});
		req.on('timeout', () => req.destroy(new Error('请求超时')));
		req.on('error', reject);
		if (body !== undefined && body !== null) {
			const payload = typeof body === 'string' || Buffer.isBuffer(body) ? body : JSON.stringify(body);
			req.setHeader('Content-Length', Buffer.byteLength(payload));
			req.write(payload);
		}
		req.end();
	});
}

async function json(url, options = {}) {
	const headers = { ...(options.headers || {}) };
	if (options.body && typeof options.body !== 'string') headers['Content-Type'] = 'application/json';
	const res = await request(url, { ...options, headers });
	return res;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/* ------------------------------------------------------- 内置模型服务 */
const FIXED_PASSWORD = 'admin123';

// 模型列表以服务自带的 .env.example 为准（避免写死后与版本脱节）
const FALLBACK_MODELS = [
	'auto', 'default', 'hy3', 'hy3-preview', 'hy4-preview', 'hy4-preview-f',
	'deepseek-v3', 'deepseek-v3.2', 'deepseek-r1', 'deepseek-v4-flash', 'deepseek-v4.1-flash',
	'glm-5.1', 'glm-5.2', 'glm-5.3', 'glm-5.3-flash',
	'kimi-k2.5', 'kimi-k2.6', 'kimi-k2.7', 'kimi-k3',
	'minimax-m3', 'codewise-navi-v1-2', 'codewise-navi-v1-2-taco',
].join(',');

function modelsFromTemplate() {
	// 1.6.x 的 .env.example 里是国际站模型（claude/gpt…），国内站应使用内置清单；
	// 因此以内置清单为准（可用 CODEBUDDY_MODELS_OVERRIDE 覆盖）。
	const override = (process.env.CODEBUDDY_MODELS_OVERRIDE || '').trim();
	return override || FALLBACK_MODELS;
}

function ensureCodebuddyEnv() {
	fs.mkdirSync(CODEBUDDY_DIR, { recursive: true });
	const envPath = path.join(CODEBUDDY_DIR, '.env');
	const models = modelsFromTemplate();
	const desired = [
		'CODEBUDDY_PASSWORD=' + FIXED_PASSWORD,
		'CODEBUDDY_HOST=127.0.0.1',
		'CODEBUDDY_PORT=' + CODEBUDDY_PORT,
		'CODEBUDDY_API_ENDPOINT=https://copilot.tencent.com',
		'CODEBUDDY_AUTH_BASE_URL=https://copilot.tencent.com',
		'CODEBUDDY_LOG_LEVEL=INFO',
		'CODEBUDDY_SSL_VERIFY=false',
		'CODEBUDDY_MODELS=' + models,
		'',
	];

	let current = '';
	if (fs.existsSync(envPath)) current = fs.readFileSync(envPath, 'utf8');
	const match = current.match(/^\s*CODEBUDDY_PASSWORD\s*=\s*(.+)$/m);
	const existing = match ? match[1].trim() : '';

	if (!existing) {
		fs.writeFileSync(envPath, desired.join('\n'), 'utf8');
		note('已生成本地服务配置（管理员密码：' + FIXED_PASSWORD + '）');
	} else if (existing !== FIXED_PASSWORD) {
		// 统一为固定密码（旧版本随机生成过密码的装机也能自动纠正）
		const replaced = match
			? current.replace(/^\s*CODEBUDDY_PASSWORD\s*=\s*.+$/m, 'CODEBUDDY_PASSWORD=' + FIXED_PASSWORD)
			: 'CODEBUDDY_PASSWORD=' + FIXED_PASSWORD + '\n' + current;
		fs.writeFileSync(envPath, replaced, 'utf8');
		note('已将本地服务管理员密码统一为 ' + FIXED_PASSWORD);
	}

	// 模型列表：若旧配置里的模型数量少于模板（例如 0.2.x 只写了 7 个），以模板为准
	if (fs.existsSync(envPath)) {
		const text = fs.readFileSync(envPath, 'utf8');
		const m = text.match(/^CODEBUDDY_MODELS=(.*)$/m);
		const currentCount = m ? m[1].split(',').map((x) => x.trim()).filter(Boolean).length : 0;
		const templateCount = models.split(',').filter(Boolean).length;
		if (currentCount < templateCount) {
			const kept = text.split(String.fromCharCode(10)).filter((line) => !line.startsWith('CODEBUDDY_MODELS='));
			while (kept.length && kept[kept.length - 1] === '') kept.pop();
			kept.push('CODEBUDDY_MODELS=' + models);
			kept.push('');
			fs.writeFileSync(envPath, kept.join(String.fromCharCode(10)), 'utf8');
			note(`模型列表已补全：${currentCount} → ${templateCount} 个`);
		}
	}

	// config/config.json 中的同名配置会覆盖 .env，需保持一致
	const cfgPath = path.join(CODEBUDDY_DIR, 'config', 'config.json');
	if (fs.existsSync(cfgPath)) {
		try {
			const cfg = JSON.parse(fs.readFileSync(cfgPath, 'utf8'));
			let changed = false;
			if (cfg.CODEBUDDY_PASSWORD !== FIXED_PASSWORD) {
				cfg.CODEBUDDY_PASSWORD = FIXED_PASSWORD;
				changed = true;
			}
			const tmplCount = models.split(',').filter(Boolean).length;
			const cfgModels = typeof cfg.CODEBUDDY_MODELS === 'string' ? cfg.CODEBUDDY_MODELS : '';
			if (cfgModels && cfgModels.split(',').filter(Boolean).length < tmplCount) {
				cfg.CODEBUDDY_MODELS = models;
				changed = true;
			}
			if (changed) {
				fs.writeFileSync(cfgPath, JSON.stringify(cfg, null, 2), 'utf8');
				note('已同步 config.json 中的密码 / 模型列表');
			}
		} catch {}
	}
	return FIXED_PASSWORD;
}

async function codebuddyHealthy() {
	try {
		const res = await request(`${CB}/health`, { timeout: 3000 });
		return res.status === 200;
	} catch {
		return false;
	}
}

async function ensureCodebuddyRunning() {
	if (await codebuddyHealthy()) {
		note('本地模型服务已在运行', 'ok');
		return;
	}
	// 1.6.x 起为源码包，用内置 Python 运行 run.py（run.py 由安装包提供）
	const runner = path.join(CODEBUDDY_DIR, 'run.py');
	// 纯净版安装包不含内置模型服务：没有 run.py 就静默跳过，不报错
	if (!fs.existsSync(runner)) return;
	const python = path.join(ROOT, 'runtime', 'py311', 'python.exe');
	if (!fs.existsSync(python)) throw new Error(`未找到内置 Python：${python}`);
	note('正在启动本地模型服务…');
	fs.mkdirSync(path.join(CODEBUDDY_DIR, 'logs'), { recursive: true });
	const out = fs.openSync(path.join(CODEBUDDY_DIR, 'logs', 'service.out.log'), 'a');
	const err = fs.openSync(path.join(CODEBUDDY_DIR, 'logs', 'service.err.log'), 'a');
	const child = spawn(python, [runner], {
		cwd: CODEBUDDY_DIR,
		detached: true,
		stdio: ['ignore', out, err],
		windowsHide: true,
		env: { ...process.env, CODEBUDDY_HOST: '127.0.0.1', CODEBUDDY_PORT: String(CODEBUDDY_PORT) },
	});
	child.unref();
	const deadline = Date.now() + 60000;
	while (Date.now() < deadline) {
		await sleep(1000);
		if (await codebuddyHealthy()) {
			note('本地模型服务已启动', 'ok');
			return;
		}
	}
	throw new Error('本地模型服务启动超时，请查看 codebuddy\\logs\\service.err.log');
}

function openInBrowser(url) {
	// 用系统默认浏览器打开。
	// 注意：不能用 `cmd /c start "" <url>`，cmd 会把 URL 里的 & 当成命令分隔符，
	// 导致 `&state=xxx` 被丢弃（认证链接失效）——这也是之前扫码后一直超时的原因。
	try {
		const child = spawn('rundll32.exe', ['url.dll,FileProtocolHandler', url], {
			detached: true,
			stdio: 'ignore',
			windowsHide: true,
		});
		child.unref();
		return;
	} catch {}
	try {
		const child = spawn('explorer.exe', [url], { detached: true, stdio: 'ignore', windowsHide: true });
		child.unref();
	} catch {}
}

/* ------------------------------------------------------------ 引导流程 */
let pollHandle = null;
let authState = '';
async function startAuth(shouldOpen = true) {
	const password = ensureCodebuddyEnv();
	// 与「凭证管理 → 开始认证」完全一致：不带 Authorization，GET /codebuddy/auth/start
	const res = await json(`${CB}/codebuddy/auth/start`, { method: 'GET' });
	const url = res.data && (res.data.verification_uri_complete || res.data.verification_uri);
	if (!url) throw new Error('获取模型认证链接失败：' + (res.text || '').slice(0, 120));
	authState = (res.data && res.data.auth_state) || '';
	state.authUrl = url;
	state.authState = authState;
	if (shouldOpen) {
		note('已生成模型认证链接，正在打开浏览器…', 'ok');
		openInBrowser(url);
	} else {
		note('已生成新的模型认证链接（请在页面上点击打开）', 'ok');
	}
	note('认证链接：' + url);
	note('请在浏览器中扫码或登录模型账号（登录成功后本页会自动继续）');
	return password;
}

async function createApiKey(password) {
	const existing = state.keyValue;
	if (existing) {
		const test = await request(`${CB}/codebuddy/v1/models`, { headers: { Authorization: `Bearer ${existing}` }, timeout: 8000 }).catch(() => null);
		if (test && test.status === 200) {
			note('复用已有的 API 密钥', 'ok');
			return existing;
		}
	}
	const res = await json(`${CB}/api/keys`, {
		method: 'POST',
		headers: { Authorization: `Bearer ${password}` },
		body: { name: KEY_NAME },
	});
	const key = res.data && res.data.key && res.data.key.key;
	if (!key) throw new Error('生成 API 密钥失败：' + (res.text || '').slice(0, 160));
	state.keyValue = key;
	note('已自动生成 API 密钥：' + key.slice(0, 8) + '…', 'ok');
	return key;
}

async function reagentLogin() {
	if (!credentials.username || !credentials.password) throw new Error('缺少管理员账号信息，无法写入模型配置');
	const res = await json(`${APP}/api/auth/login`, {
		method: 'POST',
		insecure: true,
		body: { username: credentials.username, password: credentials.password },
	});
	if (res.status !== 200) throw new Error('登录工作台失败：' + ((res.data && res.data.error) || res.status));
	const cookie = (res.headers['set-cookie'] || []).map((c) => c.split(';')[0]).join('; ');
	if (!cookie) throw new Error('登录工作台失败：未获取到会话');
	return cookie;
}

/**
 * 等待拿到管理员账号后再写入模型配置。
 * 用户可能在中途关闭页面，重新打开时页面会重新提供账号；这里最多等 30 分钟。
 */
async function waitAndWriteModel(key) {
	const deadline = Date.now() + 30 * 60 * 1000;
	let warned = false;
	while (Date.now() < deadline) {
		if (state.skipped) return;
		if (credentials.username && credentials.password) {
			state.needCredentials = false;
			try {
				await writeModelConfig(key);
				return;
			} catch (error) {
				// 账号密码不对：提示重新填写，而不是整体失败
				const message = error instanceof Error ? error.message : String(error);
				if (/登录工作台失败/.test(message)) {
					state.needCredentials = true;
					credentials = { username: '', password: '' };
					note('管理员账号校验失败，请重新填写：' + message);
					await sleep(3000);
					continue;
				}
				throw error;
			}
		}
		if (!warned) {
			state.needCredentials = true;
			note('模型密钥已生成，等待管理员账号以写入模型配置…');
			warned = true;
		}
		await sleep(3000);
	}
	throw new Error('等待管理员账号超时，请重新打开页面填写管理员账号');
}

async function writeModelConfig(apiKey) {
	const cookie = await reagentLogin();
	const result = await configureModelPlatform({
		cookie,
		appBase: APP,
		baseUrl: PLATFORM_BASE,
		apiKey,
		name: PLATFORM_NAME,
		note,
	});
	state.platformId = result.platformId;
	state.modelCount = result.modelIds.length;
	state.defaultModel = result.defaultModel;
	return result;
}

async function pollAuth(password) {
	const deadline = Date.now() + 30 * 60 * 1000;
	let tick = 0;
	while (Date.now() < deadline) {
		if (state.skipped) return false;
		if (state.error) return false;
		await sleep(5000);
		tick++;
		if (tick % 6 === 0) note('仍在等待模型账号登录…');
		let res;
		try {
			// 与「开始认证」页面一致：轮询不带 Authorization
			res = await json(`${CB}/codebuddy/auth/poll`, {
				method: 'POST',
				body: { auth_state: authState },
			});
		} catch {
			continue;
		}
		const data = res.data || {};
		const authed = res.status === 200 && (data.access_token || data.success === true);
		if (authed) {
			note('模型账号登录成功', 'ok');
			return true;
		}
		// 已存在有效凭证的情况
		try {
			const creds = await request(`${CB}/codebuddy/v1/credentials`, { headers: { Authorization: `Bearer ${password}` } });
			const list = (creds.data && creds.data.credentials) || [];
			if (list.some((c) => !c.is_expired)) {
				note('检测到已有可用的模型凭证', 'ok');
				return true;
			}
		} catch {}
	}
	throw new Error('等待模型账号登录超时（30 分钟），请点击“重试”重新开始');
}

async function runFlow() {
	state.running = true;
	state.done = false;
	state.error = null;
	try {
		note('开始自动配置…');

		// 离线/测试模式：直接使用给定密钥
		const devKey = (process.env.ONBOARD_DEV_KEY || '').trim();

		const password = devKey ? ensureCodebuddyEnv() : await startAuth();
		if (state.skipped) return;

		if (!devKey) {
			await pollAuth(password);
			if (state.skipped) return;
		} else {
			note('已启用测试密钥，跳过登录流程');
		}

		const key = devKey || (await createApiKey(password));
		await waitAndWriteModel(key);
		if (state.skipped) return;

		state.done = true;
		state.running = false;
		try {
			fs.mkdirSync(DATA_DIR, { recursive: true });
			fs.writeFileSync(path.join(DATA_DIR, 'onboarding.done'), JSON.stringify({ at: new Date().toISOString(), model: MODEL_NAME }), 'utf8');
		} catch {}
		note('全部完成，可以进入工作台', 'ok');
	} catch (error) {
		state.error = error instanceof Error ? error.message : String(error);
		state.running = false;
		note('配置失败：' + state.error);
	}
	finally {
		void 0;
	}
}

let lastRun = Promise.resolve();

function start() {
	lastRun = lastRun.then(runFlow, runFlow);
	return lastRun;
}

/* -------------------------------------------------------------- Server */
function send(res, code, obj) {
	const body = JSON.stringify(obj);
	res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
	res.end(body);
}

function readBody(req) {
	return new Promise((resolve) => {
		const chunks = [];
		req.on('data', (c) => chunks.push(c));
		req.on('end', () => {
			const text = Buffer.concat(chunks).toString('utf8');
			try {
				resolve(text ? JSON.parse(text) : {});
			} catch {
				resolve({});
			}
		});
		req.on('error', () => resolve({}));
	});
}

/* ----------------------------------------------------- CLI 辅助入口 */
const cli = process.argv.slice(2);

// --daemon-start : 以脱离父进程的方式在后台启动自身（父进程可立即退出）
if (cli.includes('--daemon-start')) {
	const child = spawn(process.execPath, [SELF], {
		detached: true,
		stdio: 'ignore',
		windowsHide: true,
		env: process.env,
	});
	child.unref();
	process.exit(0);
}

// --ensure-codebuddy : 只确保内置模型服务已启动
if (cli.includes('--ensure-codebuddy')) {
	(async () => {
		try {
			ensureCodebuddyEnv();
			await ensureCodebuddyRunning();
			process.exit(0);
		} catch (e) {
			process.exit(1);
		}
	})();
}

const server = http.createServer(async (req, res) => {
	const url = new URL(req.url || '/', `http://127.0.0.1:${ONBOARD_PORT}`);
	if (req.method === 'GET' && url.pathname === '/health') return send(res, 200, { ok: true, running: state.running, done: state.done });

	if (req.method === 'GET' && url.pathname === '/status') {
		return send(res, 200, {
			done: state.done,
			error: state.error,
			running: state.running,
			needCredentials: state.needCredentials === true,
			authUrl: state.authUrl,
			authState: state.authState || '',
			log,
		});
	}

	if (req.method === 'POST' && url.pathname === '/start') {
		const body = await readBody(req);
		const user = String(body.username || '').trim();
		const pass = String(body.password || '');
		// 允许在流程进行中补充/更新管理员账号（页面重开后用户重新填写）
		if (user && pass) {
			credentials = { username: user, password: pass };
			state.needCredentials = false;
		}
		if (state.running) return send(res, 200, { ok: true, running: true });
		start();
		return send(res, 200, { ok: true, started: true });
	}

	if (req.method === 'POST' && url.pathname === '/retry') {
		if (state.running) return send(res, 200, { ok: true, running: true });
		state.error = null;
		state.authUrl = '';
		state.done = false;
		start();
		return send(res, 200, { ok: true, started: true });
	}

	if (req.method === 'POST' && url.pathname === '/skip') {
		// 用户选择跳过自动配置，先进入工作台，稍后手动配置模型
		state.skipped = true;
		state.done = true;
		state.running = false;
		state.error = null;
		state.needCredentials = false;
		try {
			fs.mkdirSync(DATA_DIR, { recursive: true });
			fs.writeFileSync(
				path.join(DATA_DIR, 'onboarding.done'),
				JSON.stringify({ at: new Date().toISOString(), model: MODEL_NAME, manual: true }),
				'utf8',
			);
		} catch {}
		note('已跳过自动配置：进入工作台后可在模型管理面板手动配置模型', 'ok');
		return send(res, 200, { ok: true, skipped: true });
	}

	if (req.method === 'POST' && url.pathname === '/reopen') {
		// 重新生成一条新的认证链接（旧链接会失效）
		try {
			const body = await readBody(req);
			await startAuth(body.open !== false);
			return send(res, 200, { ok: true, authUrl: state.authUrl });
		} catch (error) {
			return send(res, 500, { error: error instanceof Error ? error.message : String(error) });
		}
	}

	send(res, 404, { error: 'not found' });
});

server.listen(ONBOARD_PORT, '127.0.0.1', () => {
	note(`引导服务已就绪（127.0.0.1:${ONBOARD_PORT}）`, 'ok');
	try {
		fs.mkdirSync(DATA_DIR, { recursive: true });
		fs.writeFileSync(path.join(DATA_DIR, 'onboard.pid'), String(process.pid), 'utf8');
	} catch {}
});

process.on('uncaughtException', (e) => {
	state.error = e instanceof Error ? e.message : String(e);
	note('未捕获异常：' + state.error);
});
