/**
 * 在线升级代理（由主进程按需拉起，也可以手动跑）
 *
 * 用法：
 *   node bin/update-agent.mjs --check         拉清单并输出状态（JSON）
 *   node bin/update-agent.mjs --download      下载清单里的安装包（支持断点续传）+ 校验 sha256
 *   node bin/update-agent.mjs --apply         用已下载的安装包静默升级（停服务 → 装 → 拉起客户端）
 *   node bin/update-agent.mjs --current       打印当前客户端版本
 *
 * 约定：
 *   - 清单地址：<数据目录>\client-prefs.json 的 updateBase，默认 https://reagent.ominibits.cn/updates/
 *   - 验签公钥：<安装目录>\bin\update-pubkey.pem（Ed25519，随安装包分发）
 *   - 下载目录：<数据目录>\updates\
 *   - 状态文件：<数据目录>\update.json
 */
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import https from 'node:https';
import crypto from 'node:crypto';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '..');
const dataDir = process.env.REAGENT_WEB_DATA_DIR?.trim() || path.join(root, 'data');
const prefsFile = path.join(dataDir, 'client-prefs.json');
const stateFile = path.join(dataDir, 'update.json');
const downloadDir = path.join(dataDir, 'updates');
const pubkeyFile = path.join(root, 'bin', 'update-pubkey.pem');
const clientPkg = path.join(root, 'client', 'resources', 'app', 'package.json');
const DEFAULT_BASE = 'https://reagent.ominibits.cn/updates/';

const args = process.argv.slice(2);
const action = args.includes('--download')
	? 'download'
	: args.includes('--apply')
		? 'apply'
		: args.includes('--current')
			? 'current'
			: args.includes('--auto')
				? 'auto'
				: 'check';

function log(text) {
	try {
		fs.mkdirSync(path.join(dataDir, 'logs'), { recursive: true });
		fs.appendFileSync(path.join(dataDir, 'logs', 'update.log'), `[${new Date().toISOString()}] ${text}\r\n`, 'utf8');
	} catch {}
}

function readJson(file, fallback = {}) {
	try {
		return JSON.parse(fs.readFileSync(file, 'utf8'));
	} catch {
		return fallback;
	}
}

function writeJson(file, value) {
	fs.mkdirSync(path.dirname(file), { recursive: true });
	fs.writeFileSync(file, JSON.stringify(value, null, 2), 'utf8');
}

function currentVersion() {
	try {
		return String(readJson(clientPkg, {}).version || '0.0.0');
	} catch {
		return '0.0.0';
	}
}

function compareVersion(a, b) {
	const pa = String(a).split('.').map(Number);
	const pb = String(b).split('.').map(Number);
	for (let i = 0; i < 3; i += 1) {
		const x = pa[i] || 0;
		const y = pb[i] || 0;
		if (x !== y) return x - y;
	}
	return 0;
}

function baseUrl() {
	const prefs = readJson(prefsFile, {});
	const fromPrefs = typeof prefs.updateBase === 'string' ? prefs.updateBase.trim() : '';
	const value = (fromPrefs || DEFAULT_BASE).replace(/\/+$/, '') + '/';
	return value;
}

function httpGet(url, { timeout = 20000, headers = {} } = {}) {
	return new Promise((resolve, reject) => {
		const mod = url.startsWith('https:') ? https : http;
		const req = mod.get(url, { timeout, headers, rejectUnauthorized: false }, (res) => {
			const chunks = [];
			res.on('data', (c) => chunks.push(c));
			res.on('end', () => resolve({ status: res.statusCode || 0, headers: res.headers, body: Buffer.concat(chunks) }));
		});
		req.on('timeout', () => req.destroy(new Error('请求超时')));
		req.on('error', reject);
	});
}

function verifyManifest(manifest) {
	if (!fs.existsSync(pubkeyFile)) throw new Error('缺少更新公钥 bin/update-pubkey.pem');
	const f = manifest.file || {};
	const payload = [manifest.version, manifest.minSupported, String(manifest.mandatory), manifest.publishedAt, f.name, String(f.size), f.sha256].join('|');
	const key = crypto.createPublicKey(fs.readFileSync(pubkeyFile, 'utf8'));
	const ok = crypto.verify(null, Buffer.from(payload, 'utf8'), key, Buffer.from(String(manifest.signature || ''), 'hex'));
	if (!ok) throw new Error('升级清单签名校验失败（可能被篡改）');
	return true;
}

async function fetchManifest() {
	const url = `${baseUrl()}latest.json`;
	const res = await httpGet(url, { headers: { 'Cache-Control': 'no-cache' } });
	if (res.status !== 200) throw new Error(`拉取清单失败：HTTP ${res.status}`);
	const manifest = JSON.parse(res.body.toString('utf8'));
	verifyManifest(manifest);
	return manifest;
}

async function check() {
	const version = currentVersion();
	const prefs = readJson(prefsFile, {});
	let manifest = null;
	let error = null;
	try {
		manifest = await fetchManifest();
	} catch (e) {
		error = e instanceof Error ? e.message : String(e);
	}
	const state = readJson(stateFile, {});
	state.lastCheck = new Date().toISOString();
	state.lastError = error;
	if (manifest) {
		state.latest = {
			version: manifest.version,
			minSupported: manifest.minSupported,
			mandatory: manifest.mandatory === true,
			notes: manifest.notes,
			publishedAt: manifest.publishedAt,
			file: manifest.file,
		};
		state.hasUpdate = compareVersion(manifest.version, version) > 0;
		state.skipped = prefs.skipVersion === manifest.version;
	} else {
		state.hasUpdate = false;
	}
	writeJson(stateFile, state);
	if (error) log(`检查更新失败：${error}`);
	else log(`检查更新完成：当前 ${version}，最新 ${state.latest?.version}，有更新 ${state.hasUpdate}，已跳过 ${state.skipped}`);
	console.log(JSON.stringify({ current: version, ...state }, null, 2));
	return error ? 1 : 0;
}

function downloadedPath(manifest) {
	return path.join(downloadDir, manifest.file.name);
}

async function download() {
	const state = readJson(stateFile, {});
	const manifest = state.latest;
	if (!manifest || !manifest.file) throw new Error('没有可下载的更新信息，请先 --check');
	const target = downloadedPath(manifest);
	fs.mkdirSync(downloadDir, { recursive: true });

	// 已有完整文件先校验
	if (fs.existsSync(target) && fs.statSync(target).size === manifest.file.size) {
		if (sha256File(target) === manifest.file.sha256) {
			state.downloaded = { file: target, version: manifest.version, at: new Date().toISOString() };
			writeJson(stateFile, state);
			log(`安装包已存在且校验通过：${target}`);
			console.log(target);
			return 0;
		}
		fs.rmSync(target, { force: true });
	}

	const partial = `${target}.part`;
	let start = fs.existsSync(partial) ? fs.statSync(partial).size : 0;
	if (start > manifest.file.size) {
		fs.rmSync(partial, { force: true });
		start = 0;
	}
	const url = manifest.file.url;
	await new Promise((resolve, reject) => {
		const mod = url.startsWith('https:') ? https : http;
		const req = mod.get(url, {
			timeout: 60000,
			rejectUnauthorized: false,
			headers: start > 0 ? { Range: `bytes=${start}-` } : {},
		}, (res) => {
			if (![200, 206].includes(res.statusCode || 0)) {
				reject(new Error(`下载失败：HTTP ${res.statusCode}`));
				return;
			}
			const out = fs.createWriteStream(partial, { flags: start > 0 ? 'a' : 'w' });
			let received = start;
			let lastLog = Date.now();
			res.on('data', (chunk) => {
				received += chunk.length;
				if (Date.now() - lastLog > 5000) {
					lastLog = Date.now();
					log(`下载中 ${(received / 1048576).toFixed(1)}/${(manifest.file.size / 1048576).toFixed(1)} MiB`);
				}
			});
			res.pipe(out);
			out.on('finish', () => out.close(() => resolve()));
			out.on('error', reject);
		});
		req.on('timeout', () => req.destroy(new Error('下载超时')));
		req.on('error', reject);
	});

	const got = sha256File(partial);
	if (got !== manifest.file.sha256) {
		fs.rmSync(partial, { force: true });
		throw new Error(`安装包校验失败：期望 ${manifest.file.sha256.slice(0, 16)}… 实际 ${got.slice(0, 16)}…`);
	}
	fs.renameSync(partial, target);
	state.downloaded = { file: target, version: manifest.version, at: new Date().toISOString() };
	writeJson(stateFile, state);
	log(`下载完成并校验通过：${target}（${manifest.version}）`);
	console.log(target);
	return 0;
}

function sha256File(file) {
	const hash = crypto.createHash('sha256');
	const fd = fs.openSync(file, 'r');
	const buf = Buffer.allocUnsafe(4 * 1024 * 1024);
	try {
		let n;
		while ((n = fs.readSync(fd, buf, 0, buf.length, null)) > 0) hash.update(buf.subarray(0, n));
	} finally {
		fs.closeSync(fd);
	}
	return hash.digest('hex');
}

function run(cmd, cmdArgs, { wait = true, timeout = 180000 } = {}) {
	const child = spawn('cmd.exe', ['/c', 'call', cmd, ...cmdArgs], {
		cwd: root,
		env: { ...process.env, REAGENT_WEB_DATA_DIR: dataDir },
		stdio: 'ignore',
		windowsHide: true,
	});
	if (!wait) return child;
	return new Promise((resolve) => {
		const timer = setTimeout(() => {
			try { child.kill(); } catch {}
			resolve(1);
		}, timeout);
		child.on('exit', (code) => {
			clearTimeout(timer);
			resolve(code ?? 0);
		});
	});
}

async function apply() {
	const state = readJson(stateFile, {});
	const downloaded = state.downloaded;
	if (!downloaded || !downloaded.file || !fs.existsSync(downloaded.file)) throw new Error('没有已下载的安装包，请先 --download');
	log(`开始静默升级到 ${downloaded.version}：${downloaded.file}`);
	await run(path.join(root, 'bin', 'server-stop.cmd'), [], { wait: true, timeout: 90000 });
	// 安装器：/S 静默，目录沿用注册表里记录的安装目录/数据目录
	const installer = spawn(downloaded.file, ['/S'], { detached: true, stdio: 'ignore', windowsHide: true });
	installer.unref();
	log(`安装器已启动 pid=${installer.pid}`);
	console.log('installer started');
	return 0;
}

async function auto() {
	const code = await check();
	if (code !== 0) return code;
	const state = readJson(stateFile, {});
	const prefs = readJson(prefsFile, {});
	if (!state.hasUpdate) return 0;
	if (state.skipped || prefs.skipVersion === state.latest?.version) {
		log(`跳过用户标记的版本 ${state.latest?.version}`);
		return 0;
	}
	if (state.downloaded && state.downloaded.version === state.latest?.version) {
		log(`安装包已就绪：${state.downloaded.file}`);
		return 0;
	}
	return download().then(() => 0).catch((e) => {
		log(`自动下载失败：${e instanceof Error ? e.message : String(e)}`);
		return 1;
	});
}

if (action === 'current') {
	console.log(currentVersion());
} else if (action === 'download') {
	process.exit(await download().then(() => 0).catch((e) => {
		log(`下载失败：${e instanceof Error ? e.message : String(e)}`);
		console.error(e instanceof Error ? e.message : String(e));
		return 1;
	}));
} else if (action === 'auto') {
	process.exit(await auto());
} else if (action === 'apply') {
	process.exit(await apply().then(() => 0).catch((e) => {
		log(`升级失败：${e instanceof Error ? e.message : String(e)}`);
		console.error(e instanceof Error ? e.message : String(e));
		return 1;
	}));
} else {
	process.exit(await check());
}
