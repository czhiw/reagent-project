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
const LOG_DIR = path.join(dataDir, 'logs');
const LOG_FILE = path.join(LOG_DIR, 'tunnel.log');

const args = process.argv.slice(2);
const action = args.includes('--status')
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
		await heartbeat(state);
		return 0;
	}
	if (running && changed) {
		log('网关配置有变化，重启 frpc 以应用新配置');
		stop();
	}

	if (!fs.existsSync(FRPC)) {
		log(`缺少 ${FRPC}`);
		console.error('缺少 bin/frpc.exe，安装包可能不完整');
		return 3;
	}

	startFrpc(state);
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
				startFrpc(state);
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
