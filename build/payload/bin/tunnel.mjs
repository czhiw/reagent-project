/**
 * ReAgent 公网隧道客户端（frpc 守护 + 机器码注册）
 *
 * 用法：
 *   node bin/tunnel.mjs --ensure     注册（如需）并确保 frpc 在运行（幂等，可反复调用）
 *   node bin/tunnel.mjs --status     打印当前公网地址与 frpc 状态
 *   node bin/tunnel.mjs --refresh    强制重新注册（换端口 / 刷新 token）
 *   node bin/tunnel.mjs --stop       停止 frpc 与守护进程
 *
 * 约定：
 *   - 机器码取自 <数据目录>\license\license.lic 的 code 字段（就是授权页显示的那串）
 *   - 网关地址：环境变量 REAGENT_GATEWAY > <安装目录>\bin\gateway-url.txt > 内置默认值
 *   - 结果写 <数据目录>\gateway.json（url / port / token），二维码与托盘都读它
 */
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import https from 'node:https';
import os from 'node:os';
import crypto from 'node:crypto';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '..');
const dataDir =
	process.env.REAGENT_WEB_DATA_DIR?.trim() ||
	path.join(root, 'data');

const GATEWAY_DEFAULT = 'http://39.107.204.56:8099';
const FRPC = path.join(root, 'bin', 'frpc.exe');
const FRPC_TOML = path.join(dataDir, 'frpc.toml');
const STATE_FILE = path.join(dataDir, 'gateway.json');
const PID_FILE = path.join(dataDir, 'tunnel.pid');
const STATUS_FILE = path.join(dataDir, 'tunnel-status.json');
// 与安装包内置的 bin/frpc.exe 完全一致；缺失/被改就自动从网关重新拉
const FRPC_SHA256 = 'b8580b916ecb2e27ecc348bc67bc8b93b0e65266f85fd5d703e2f2f69862b089';
const UPDATES_BASE_DEFAULT = 'https://reagent.ominibits.cn/updates/';
const LOG_DIR = path.join(dataDir, 'logs');
const LOG_FILE = path.join(LOG_DIR, 'tunnel.log');

const args = process.argv.slice(2);
const action = args.includes('--repair')
	? 'repair'
	: args.includes('--status')
		? 'status'
		: args.includes('--stop')
			? 'stop'
			: args.includes('--refresh')
				? 'refresh'
				: args.includes('--daemon')
					? 'daemon'
					: 'ensure';

function log(text) {
	try {
		fs.mkdirSync(LOG_DIR, { recursive: true });
		fs.appendFileSync(LOG_FILE, `[${new Date().toISOString()}] ${text}\r\n`, 'utf8');
	} catch {}
}

function gatewayBase() {
	const fromEnv = (process.env.REAGENT_GATEWAY || '').trim();
	if (fromEnv) return fromEnv.replace(/\/+$/, '');
	try {
		const file = path.join(root, 'bin', 'gateway-url.txt');
		if (fs.existsSync(file)) {
			const value = fs.readFileSync(file, 'utf8').trim();
			if (value) return value.replace(/\/+$/, '');
		}
	} catch {}
	return GATEWAY_DEFAULT;
}

function enrollSecret() {
	try {
		const file = path.join(root, 'bin', 'gateway-enroll.txt');
		if (fs.existsSync(file)) return fs.readFileSync(file, 'utf8').trim();
	} catch {}
	return '';
}

function machineCode() {
	try {
		const lic = JSON.parse(fs.readFileSync(path.join(dataDir, 'license', 'license.lic'), 'utf8'));
		const code = String(lic.code || '').toLowerCase();
		if (/^[0-9a-f]{128}$/.test(code)) return code;
	} catch {}
	return '';
}

function readState() {
	try {
		return JSON.parse(fs.readFileSync(STATE_FILE, 'utf8'));
	} catch {
		return null;
	}
}

function writeState(state) {
	fs.mkdirSync(dataDir, { recursive: true });
	fs.writeFileSync(STATE_FILE, JSON.stringify(state, null, 2), 'utf8');
}

function request(url, { method = 'GET', body, timeout = 15000 } = {}) {
	return new Promise((resolve, reject) => {
		const mod = url.startsWith('https:') ? https : http;
		const payload = body === undefined ? null : JSON.stringify(body);
		const req = mod.request(
			url,
			{
				method,
				timeout,
				rejectUnauthorized: false,
				headers: payload
					? { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(payload) }
					: {},
			},
			(res) => {
				const chunks = [];
				res.on('data', (c) => chunks.push(c));
				res.on('end', () => {
					const text = Buffer.concat(chunks).toString('utf8');
					let data = null;
					try {
						data = text ? JSON.parse(text) : null;
					} catch {
						data = { raw: text.slice(0, 200) };
					}
					resolve({ status: res.statusCode || 0, data });
				});
			},
		);
		req.on('timeout', () => req.destroy(new Error('请求超时')));
		req.on('error', reject);
		if (payload) req.write(payload);
		req.end();
	});
}

function frpcConfig(state) {
	return `serverAddr = "${state.host}"
serverPort = ${state.frpsPort}
auth.method = "token"
auth.token = "${state.frpsToken}"
transport.tls.enable = true
log.to = ${JSON.stringify(LOG_FILE.replaceAll('\\', '/'))}
log.level = "info"
log.maxDays = 3

[[proxies]]
name = "${state.proxyName}"
type = "tcp"
localIP = "127.0.0.1"
localPort = ${state.localPort}
remotePort = ${state.backendPort}
`;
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

function writeStatus(patch) {
	let current = {};
	try {
		current = JSON.parse(fs.readFileSync(STATUS_FILE, 'utf8'));
	} catch {}
	const next = { ...current, ...patch, updatedAt: new Date().toISOString() };
	try {
		fs.mkdirSync(dataDir, { recursive: true });
		fs.writeFileSync(STATUS_FILE, JSON.stringify(next, null, 2), 'utf8');
	} catch {}
	return next;
}

function updatesBase() {
	try {
		const prefs = JSON.parse(fs.readFileSync(path.join(dataDir, 'client-prefs.json'), 'utf8'));
		if (typeof prefs.updateBase === 'string' && prefs.updateBase.trim()) {
			return prefs.updateBase.trim().replace(/\/+$/, '') + '/';
		}
	} catch {}
	return UPDATES_BASE_DEFAULT;
}

function downloadTo(url, dest) {
	return new Promise((resolve, reject) => {
		const mod = url.startsWith('https:') ? https : http;
		const req = mod.get(url, { timeout: 60000, rejectUnauthorized: false }, (res) => {
			if ((res.statusCode || 0) !== 200) {
				res.resume();
				reject(new Error(`下载失败：HTTP ${res.statusCode}`));
				return;
			}
			const tmp = `${dest}.download`;
			fs.mkdirSync(path.dirname(dest), { recursive: true });
			const out = fs.createWriteStream(tmp);
			res.pipe(out);
			out.on('finish', () => out.close(() => {
				try {
					fs.renameSync(tmp, dest);
					resolve(true);
					return;
				} catch (error) {
					const code = error && error.code;
					if (code === 'EPERM' || code === 'EBUSY' || code === 'EACCES') {
						// 目标 exe 正在运行（被锁）→ 结束 frpc 后重试一次
						try {
							killAllFrpc();
							const until = Date.now() + 5000;
							while (Date.now() < until) {
								try {
									fs.renameSync(tmp, dest);
									resolve(true);
									return;
								} catch {}
								try {
									Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 300);
								} catch {}
							}
						} catch {}
					}
					try { fs.rmSync(tmp, { force: true }); } catch {}
					reject(error);
				}
			}));
			out.on('error', reject);
		});
		req.on('timeout', () => req.destroy(new Error('下载超时')));
		req.on('error', reject);
	});
}

/** 确保 bin/frpc.exe 存在且未被篡改；缺失就从网关自动下载 */
async function ensureFrpcFile({ force = false } = {}) {
	if (fs.existsSync(FRPC)) {
		try {
			if (sha256File(FRPC) === FRPC_SHA256) {
				// 文件是好的就不要再覆盖：Windows 下正在运行的 exe 无法被 rename 覆盖（EPERM）
				writeStatus({ frpcPresent: true, needsRepair: false, reason: '' });
				return true;
			}
			log('frpc.exe 校验值不匹配（可能被杀毒软件改过），重新下载');
		} catch {}
	}
	const url = updatesBase() + 'frpc.exe';
	log(`正在从网关获取 frpc.exe：${url}`);
	try {
		await downloadTo(url, FRPC);
		const got = sha256File(FRPC);
		if (got !== FRPC_SHA256) {
			try { fs.rmSync(FRPC, { force: true }); } catch {}
			throw new Error(`frpc.exe 校验失败（期望 ${FRPC_SHA256.slice(0, 12)}… 实际 ${got.slice(0, 12)}…）`);
		}
		writeStatus({ ok: false, needsRepair: false, frpcPresent: true, reason: '', lastRepair: new Date().toISOString() });
		log('frpc.exe 已恢复');
		return true;
	} catch (error) {
		const message = error instanceof Error ? error.message : String(error);
		log(`frpc.exe 不可用：${message}`);
		writeStatus({
			ok: false,
			needsRepair: true,
			frpcPresent: false,
			reason: `缺少 bin/frpc.exe（${message}）。通常是安全软件把它隔离了，请把安装目录加入白名单。`,
		});
		return false;
	}
}

/** 同一台机器只允许一个 frpc（多个会撞 proxy 名，导致间歇性 502） */
function killAllFrpc() {
	const r = spawnSync('taskkill.exe', ['/IM', 'frpc.exe', '/F'], { encoding: 'utf8', windowsHide: true });
	if ((r.stdout || '').includes('SUCCESS') || (r.stdout || '').includes('成功')) log('已结束旧的 frpc 进程');
}

/** 等 frpc 把 proxy 挂上去（成功/失败都从日志判断） */
function waitProxyRegistered(timeoutMs = 20000) {
	const deadline = Date.now() + timeoutMs;
	while (Date.now() < deadline) {
		let text = '';
		try {
			text = fs.readFileSync(LOG_FILE, 'utf8');
		} catch {}
		const tail = text.slice(-4000);
		if (/start proxy success/i.test(tail)) return { ok: true };
		if (/already exists|port already used|port.*in use/i.test(tail)) return { ok: false, reason: 'duplicate' };
		const start = Date.now();
		while (Date.now() - start < 800) {}
	}
	return { ok: false, reason: 'timeout' };
}

function pidAlive(pid) {
	try {
		process.kill(pid, 0);
		return true;
	} catch {
		return false;
	}
}

function runningFrpcPid() {
	try {
		const pid = Number(fs.readFileSync(PID_FILE, 'utf8').trim());
		if (Number.isInteger(pid) && pid > 0 && pidAlive(pid)) return pid;
	} catch {}
	const viaTasklist = spawnSync('tasklist.exe', ['/FI', 'IMAGENAME eq frpc.exe', '/FO', 'CSV', '/NH'], {
		encoding: 'utf8',
		windowsHide: true,
	});
	const line = (viaTasklist.stdout || '').split(/\r?\n/).find((l) => /frpc\.exe/i.test(l));
	if (line) {
		const pid = Number(line.split('","')[1]?.replace(/"/g, ''));
		if (Number.isInteger(pid) && pid > 0) return pid;
	}
	return 0;
}

function startFrpc(state) {
	fs.mkdirSync(LOG_DIR, { recursive: true });
	// 先杀掉可能残留的 frpc：多个实例会撞 proxy 名（日志 already exists），导致间歇性 502
	killAllFrpc();
	fs.writeFileSync(FRPC_TOML, frpcConfig(state), 'utf8');
	const out = fs.openSync(LOG_FILE, 'a');
	const child = spawn(FRPC, ['-c', FRPC_TOML], {
		cwd: root,
		detached: true,
		stdio: ['ignore', out, out],
		windowsHide: true,
	});
	fs.closeSync(out);
	child.unref();
	fs.writeFileSync(PID_FILE, String(child.pid), 'utf8');
	log(`frpc 已启动 pid=${child.pid} remotePort=${state.backendPort}`);
	return child.pid;
}

async function register(code) {
	const base = gatewayBase();
	const { status, data } = await request(`${base}/api/tunnel/register`, {
		method: 'POST',
		body: { machineCode: code, version: readVersion(), enroll: enrollSecret() },
	});
	if (status !== 200 || !data || !data.url) {
		throw new Error(`注册失败（HTTP ${status}）：${data?.error || '未知错误'}`);
	}
	const state = {
		url: data.url,
		host: data.host,
		port: data.port,
		backendPort: data.backendPort,
		token: data.token,
		frpsHost: data.frpsHost,
		frpsPort: data.frpsPort,
		frpsToken: data.frpsToken,
		proxyName: data.proxyName,
		localPort: Number(process.env.WEB_PORT || 8787),
		machineCode: code,
		gateway: base,
		updatedAt: new Date().toISOString(),
	};
	writeState(state);
	log(`注册成功 ${state.url}（后端 ${state.backendPort}）`);
	return state;
}

function readVersion() {
	try {
		return JSON.parse(fs.readFileSync(path.join(root, 'client', 'resources', 'app', 'package.json'), 'utf8')).version || '';
	} catch {
		return '';
	}
}

async function heartbeat(state) {
	try {
		const { status } = await request(`${gatewayBase()}/api/tunnel/heartbeat`, {
			method: 'POST',
			body: { machineCode: state.machineCode, token: state.token },
		});
		if (status === 403) log('心跳被拒绝（机器已停用？）');
	} catch (error) {
		log(`心跳失败：${error instanceof Error ? error.message : String(error)}`);
	}
}

async function ensure() {
	const code = machineCode();
	if (!code) {
		log('未找到机器码（缺少 license/license.lic），跳过公网隧道');
		console.error('未找到机器码：请先完成授权再启用公网访问');
		return 2;
	}

	// 每次都向网关要一次配置（幂等，端口不变）：这样换网关地址/换域名/换 token 时，
	// 已装机器只要重启一次服务就能自动跟上，不需要重新安装。
	let cached = readState();
	let state = cached;
	try {
		state = await register(code);
	} catch (error) {
		if (cached && cached.machineCode === code) {
			log(`注册失败，沿用上次配置：${error instanceof Error ? error.message : String(error)}`);
			state = cached;
		} else {
			throw error;
		}
	}

	const changed =
		!cached ||
		cached.host !== state.host ||
		cached.backendPort !== state.backendPort ||
		cached.token !== state.token ||
		cached.frpsHost !== state.frpsHost ||
		cached.frpsPort !== state.frpsPort ||
		cached.proxyName !== state.proxyName ||
		!fs.existsSync(FRPC_TOML);

	const running = runningFrpcPid();
	if (running && !changed) {
		console.log(`frpc 已在运行（pid ${running}）：${state.url}`);
		writeStatus({
			ok: true,
			needsRepair: false,
			frpcPresent: true,
			url: state.url,
			port: state.port,
			frpcPid: running,
			reason: '',
		});
		await heartbeat(state);
		return 0;
	}
	if (running && changed) {
		log('网关配置有变化，重启 frpc 以应用新配置');
		stop();
	}

	if (!(await ensureFrpcFile())) {
		console.error('缺少 bin/frpc.exe，且从网关恢复失败（请把安装目录加入安全软件白名单）');
		return 3;
	}

	startFrpc(state);

	// 校验是否真的注册上了（多余实例会报 already exists）
	const registered = waitProxyRegistered(20000);
	if (!registered.ok) {
		log(`frpc 注册未成功（${registered.reason}），重启一次`);
		killAllFrpc();
		try { fs.rmSync(PID_FILE, { force: true }); } catch {}
		await new Promise((r) => setTimeout(r, 1500));
		startFrpc(state);
		const retry = waitProxyRegistered(20000);
		if (!retry.ok) {
			log(`frpc 仍然注册失败（${retry.reason}）`);
			writeStatus({ ok: false, needsRepair: false, frpcPresent: true, reason: `隧道注册失败：${retry.reason}` });
		}
	}
	// 等服务端把代理挂上，再校验一次公网连通性（不阻塞太久）
	await new Promise((r) => setTimeout(r, 2500));
	try {
		const probe = await request(`${state.url}api/healthz`, { timeout: 8000 });
		log(`公网自检 ${state.url}api/healthz -> ${probe.status}`);
	} catch (error) {
		log(`公网自检失败：${error instanceof Error ? error.message : String(error)}`);
	}
	await heartbeat(state);
	console.log(`公网地址：${state.url}`);
	return 0;
}

async function status() {
	const state = readState();
	if (!state) {
		console.log('尚未注册公网隧道');
		return 1;
	}
	const pid = runningFrpcPid();
	console.log(JSON.stringify({ url: state.url, port: state.port, backendPort: state.backendPort, frpcPid: pid || null, updatedAt: state.updatedAt }, null, 2));
	return 0;
}

function stop() {
	const pid = runningFrpcPid();
	if (pid) {
		spawnSync('taskkill.exe', ['/PID', String(pid), '/T', '/F'], { windowsHide: true });
		log(`已结束 frpc pid=${pid}`);
	}
	try {
		fs.rmSync(PID_FILE, { force: true });
	} catch {}
	console.log('已停止公网隧道');
	return 0;
}

if (action === 'status') {
	process.exit(await status());
} else if (action === 'stop') {
	process.exit(stop());
} else if (action === 'repair') {
	const ok = await ensureFrpcFile({ force: true });
	if (!ok) process.exit(3);
	try { fs.rmSync(PID_FILE, { force: true }); } catch {}
	killAllFrpc();
	try {
		process.exit(await ensure());
	} catch (error) {
		log(`repair 失败：${error instanceof Error ? error.message : String(error)}`);
		process.exit(1);
	}
} else if (action === 'daemon') {
	try {
		const code = await ensure();
		if (code !== 0) process.exit(code);
	} catch (error) {
		log(`ensure 失败：${error instanceof Error ? error.message : String(error)}`);
		process.exit(1);
	}
	// 常驻：60 秒心跳 + frpc 掉线自动重拉
	setInterval(async () => {
		const state = readState();
		if (!state) return;
		if (!runningFrpcPid()) {
			log('检测到 frpc 未运行，尝试重连');
			try {
				const pid = startFrpc(state);
				writeStatus({ ok: true, needsRepair: false, frpcPresent: true, url: state.url, port: state.port, frpcPid: pid, reason: '' });
			} catch (error) {
				log(`重连失败：${error instanceof Error ? error.message : String(error)}`);
			}
		} else {
			await heartbeat(state);
		}
	}, 60_000);
	setInterval(() => {}, 1 << 30);
} else {
	try {
		process.exit(await ensure());
	} catch (error) {
		log(`ensure 失败：${error instanceof Error ? error.message : String(error)}`);
		console.error(error instanceof Error ? error.message : String(error));
		process.exit(1);
	}
}
