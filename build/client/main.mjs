/**
 * ReAgent 桌面客户端（Electron 主进程）
 *
 * 布局假设（安装目录 <root>）：
 *   <root>\client\ReAgent.exe        ← 本程序
 *   <root>\runtime\node\node.exe    ← 内置 Node
 *   <root>\app\launcher.mjs         ← 工作台启动器（起/停服务）
 *   <root>\reagent.ico
 *
 * 行为：
 *   - 单实例；第二次启动只把窗口拉到前台
 *   - 启动时先探活 https://127.0.0.1:<port>/api/healthz，不通就用内置 Node 起服务
 *   - 关窗口 = 收进托盘（服务继续跑）；托盘「退出」才真正退出并停止服务
 *   - 托盘菜单：打开工作台 / 打开数据目录 / 查看日志 / 重启服务 / 开机自启 / 退出
 *   - 只对 127.0.0.1 / localhost 忽略证书错误（自签名证书）
 */
import { app, BrowserWindow, Tray, Menu, shell, dialog, nativeImage, session, clipboard } from 'electron';
import fs from 'node:fs';
import path from 'node:path';
import https from 'node:https';
import net from 'node:net';
import { spawn, spawnSync } from 'node:child_process';

const exeDir = path.dirname(app.getPath('exe'));
const root = path.resolve(exeDir, '..');
const nodeExe = path.join(root, 'runtime', 'node', 'node.exe');
const launcher = path.join(root, 'app', 'launcher.mjs');
const iconPath = path.join(root, 'reagent.ico');
const port = Number(process.env.WEB_PORT || 8787);
const baseUrl = `https://127.0.0.1:${port}`;
const startHidden = process.argv.includes('--hidden');

function regQuery(name) {
	try {
		const r = spawnSync('reg.exe', ['query', 'HKCU\\Software\\Reagent', '/v', name], {
			encoding: 'utf8',
			windowsHide: true,
		});
		const m = (r.stdout || '').match(new RegExp(`${name}\\s+REG_SZ\\s+([^\\r\\n]+)`, 'i'));
		return m ? m[1].trim() : '';
	} catch {
		return '';
	}
}

const dataDir =
	process.env.REAGENT_CLIENT_DATA_DIR ||
	regQuery('DataDir') ||
	process.env.REAGENT_WEB_DATA_DIR ||
	path.join(process.env.LOCALAPPDATA || '', 'Reagent', 'data');
const webLog = path.join(dataDir, 'web.log');
const startLog = path.join(dataDir, 'start.log');
const prefsFile = path.join(dataDir, 'client-prefs.json');
const childEnv = { ...process.env, REAGENT_WEB_DATA_DIR: dataDir, WEB_PORT: String(port) };

process.on('uncaughtException', (error) => {
	clientLog('uncaughtException: ' + (error && error.stack ? error.stack : String(error)));
});
process.on('unhandledRejection', (error) => {
	clientLog('unhandledRejection: ' + (error && error.stack ? error.stack : String(error)));
});

// ---- 单实例：按「Windows 会话」隔离 --------------------------------------
// Electron 的 requestSingleInstanceLock() 是跨会话的：如果某个实例在 Session 0
// （服务会话，没有桌面，例如被脚本/服务拉起）持有锁，用户在 RDP 会话里双击就会
// 立刻退出、看不到任何窗口。这里改成「每个会话一个实例」：
//   - 本会话已有活实例 → 退出（并把窗口交给它显示）
//   - 本会话没有 → 即使锁被别的会话占着，也照常启动
const SESSION_KEY = (process.env.SESSIONNAME || 'unknown').trim() || 'unknown';
const INSTANCES_FILE = path.join(dataDir, 'client-instances.json');

function readInstances() {
	try {
		return JSON.parse(fs.readFileSync(INSTANCES_FILE, 'utf8'));
	} catch {
		return {};
	}
}

function writeInstances(map) {
	try {
		fs.mkdirSync(dataDir, { recursive: true });
		fs.writeFileSync(INSTANCES_FILE, JSON.stringify(map, null, 2), 'utf8');
	} catch {}
}

function instanceAliveInMySession() {
	const map = readInstances();
	const entry = map[SESSION_KEY];
	if (!entry || !Number.isInteger(entry.pid) || entry.pid <= 0) return false;
	if (entry.pid === process.pid) return false;
	try {
		process.kill(entry.pid, 0);
		return true;
	} catch {
		return false;
	}
}

function registerInstance() {
	const map = readInstances();
	map[SESSION_KEY] = { pid: process.pid, at: new Date().toISOString() };
	writeInstances(map);
}

function unregisterInstance() {
	const map = readInstances();
	if (map[SESSION_KEY] && map[SESSION_KEY].pid === process.pid) {
		delete map[SESSION_KEY];
		writeInstances(map);
	}
}


let mainWindow = null;
let splashWindow = null;
let tray = null;
let quitting = false;
let serverStartedByUs = false;

function readPrefs() {
	try {
		return JSON.parse(fs.readFileSync(prefsFile, 'utf8'));
	} catch {
		return {};
	}
}
function writePrefs(patch) {
	try {
		fs.mkdirSync(dataDir, { recursive: true });
		fs.writeFileSync(prefsFile, JSON.stringify({ ...readPrefs(), ...patch }, null, 2), 'utf8');
	} catch {}
}

function health() {
	return new Promise((resolve) => {
		const req = https.get(
			`${baseUrl}/api/healthz`,
			{ rejectUnauthorized: false, timeout: 3000 },
			(res) => {
				res.resume();
				resolve(res.statusCode === 200);
			},
		);
		req.on('timeout', () => {
			req.destroy();
			resolve(false);
		});
		req.on('error', () => resolve(false));
	});
}

const delay = (ms) => new Promise((r) => setTimeout(r, ms));

function runCmdScript(name, args = [], { wait = false, timeoutMs = 180000 } = {}) {
	const file = path.join(root, 'bin', name);
	if (!fs.existsSync(file)) return null;
	// 注意：不能自己加引号（`cmd /c "path"` 在没有空格的路径上会解析失败），
	// 用 call + 裸路径，Node 会在路径含空格时自动加引号。
	// 注意：这里不能加 detached:true。Windows 下 detached 会让 cmd.exe 新建一个控制台，
	// 而系统默认终端是 Windows Terminal，于是脚本里的 netstat/findstr 等会闪出一堆窗口。
	// windowsHide + 不 detached 时，控制台是隐藏创建的，子进程也不会随客户端退出而结束。
	const child = spawn('cmd.exe', ['/c', 'call', file, ...args], {
		cwd: root,
		env: childEnv,
		stdio: 'ignore',
		windowsHide: true,
	});
	if (!wait) {
		child.unref();
		return child;
	}
	return new Promise((resolve) => {
		const timer = setTimeout(() => {
			try { child.kill(); } catch {}
			resolve(1);
		}, timeoutMs);
		child.on('exit', (code) => {
			clearTimeout(timer);
			resolve(code ?? 0);
		});
		child.on('error', () => {
			clearTimeout(timer);
			resolve(1);
		});
	});
}

function runNodeScript(scriptRelPath, args = []) {
	const file = path.join(root, ...scriptRelPath.split('/'));
	if (!fs.existsSync(file)) {
		clientLog(`缺少脚本：${file}`);
		return null;
	}
	const child = spawn(nodeExe, [file, ...args], {
		cwd: root,
		env: childEnv,
		stdio: 'ignore',
		windowsHide: true,
	});
	child.unref();
	clientLog(`启动 node ${scriptRelPath} ${args.join(' ')}（pid ${child.pid}）`);
	return child;
}

function clientLog(text) {
	try {
		fs.mkdirSync(dataDir, { recursive: true });
		fs.appendFileSync(path.join(dataDir, 'client.log'), `[${new Date().toISOString()}] ${text}
`, 'utf8');
	} catch {}
}

function portUp(port, timeoutMs = 2000) {
	return new Promise((resolve) => {
		const socket = net.createConnection({ host: '127.0.0.1', port });
		let done = false;
		const finish = (ok) => {
			if (done) return;
			done = true;
			try { socket.destroy(); } catch {}
			resolve(ok);
		};
		socket.setTimeout(timeoutMs);
		socket.once('connect', () => finish(true));
		socket.once('timeout', () => finish(false));
		socket.once('error', () => finish(false));
	});
}

function runLauncher(action, timeoutMs = 120000) {
	if (!fs.existsSync(nodeExe) || !fs.existsSync(launcher)) return { status: 1, stderr: '缺少内置 Node 或 launcher.mjs' };
	return spawnSync(nodeExe, [launcher, action], {
		cwd: root,
		env: childEnv,
		encoding: 'utf8',
		timeout: timeoutMs,
		windowsHide: true,
	});
}

async function ensureServer(status) {
	// 注意：不能直接调 app/launcher.mjs —— 它只起 8787 工作台本体，
	// 内置模型服务（8001）与引导服务（8799）是 bin/server-start.cmd 里用 onboard.mjs 拉起来的。
	const alreadyUp = await health();
	if (!alreadyUp) {
		status('正在启动工作台服务…');
		if (!fs.existsSync(nodeExe)) throw new Error(`找不到内置 Node：${nodeExe}`);
		if (!fs.existsSync(launcher)) throw new Error(`找不到启动器：${launcher}`);
		runCmdScript('server-start.cmd');
		serverStartedByUs = true;
		const deadline = Date.now() + 180000;
		let waited = 0;
		while (Date.now() < deadline) {
			await delay(1000);
			waited += 1;
			if (waited % 5 === 0) status(`正在启动工作台服务…（${waited} 秒）`);
			if (await health()) break;
		}
		if (!(await health())) return false;
	}

	await ensureModelService(status);
	return true;
}

/**
 * 保证本地模型服务（8001）与引导服务（8799）都在跑。
 * 不依赖 server-start.cmd 的尾部步骤（脚本里 launcher 一旦返回非 0 就会 goto :end 跳过它们），
 * 直接用内置 node 调 bin/onboard.mjs，超时也更宽松。
 */
async function ensureModelService(status) {
	if (!(await portUp(8799))) {
		runNodeScript('bin/onboard.mjs', ['--daemon-start']);
		const d = Date.now() + 15000;
		while (Date.now() < d) {
			if (await portUp(8799)) break;
			await delay(500);
		}
	}
	if (await portUp(8001)) {
		clientLog('模型服务已在运行（8001）');
		return true;
	}
	status('正在启动模型服务…');
	runNodeScript('bin/onboard.mjs', ['--ensure-codebuddy']);
	const deadline = Date.now() + 120000;
	let waited = 0;
	while (Date.now() < deadline) {
		if (await portUp(8001)) {
			clientLog(`模型服务已启动（${waited}s）`);
			return true;
		}
		await delay(1000);
		waited += 1;
		if (waited % 10 === 0) status(`正在启动模型服务…（${waited} 秒）`);
	}
	clientLog('模型服务启动超时（120s），见 codebuddy\logs\service.err.log');
	status('模型服务启动较慢，先进入工作台…');
	await delay(800);
	return false;
}

function tail(file, lines = 15) {
	try {
		return fs
			.readFileSync(file, 'utf8')
			.split(/\r?\n/)
			.filter(Boolean)
			.slice(-lines)
			.join('\n');
	} catch {
		return '';
	}
}

function createSplash() {
	splashWindow = new BrowserWindow({
		width: 460,
		height: 260,
		frame: false,
		resizable: false,
		show: false,
		backgroundColor: '#0f172a',
		icon: fs.existsSync(iconPath) ? iconPath : undefined,
		webPreferences: { contextIsolation: true, nodeIntegration: false },
	});
	splashWindow.loadFile(path.join(exeDir, 'resources', 'app', 'splash.html'));
	splashWindow.once('ready-to-show', () => splashWindow && splashWindow.show());
}

function splashStatus(text) {
	try {
		splashWindow?.webContents.executeJavaScript(`window.setStatus && window.setStatus(${JSON.stringify(text)})`);
	} catch {}
}

function createWindow() {
	mainWindow = new BrowserWindow({
		width: 1440,
		height: 920,
		minWidth: 1024,
		minHeight: 700,
		show: false,
		title: 'ReAgent 工作台',
		backgroundColor: '#0f172a',
		icon: fs.existsSync(iconPath) ? iconPath : undefined,
		autoHideMenuBar: true,
		webPreferences: {
			contextIsolation: true,
			nodeIntegration: false,
			spellcheck: false,
		},
	});

	mainWindow.on('close', (event) => {
		if (quitting) return;
		event.preventDefault();
		mainWindow.hide();
		notifyTrayOnce();
	});
	mainWindow.webContents.on('did-fail-load', (e, code, desc, url) => {
		clientLog(`页面加载失败 ${code} ${desc} ${url}`);
	});
	mainWindow.webContents.on('render-process-gone', (e, details) => {
		clientLog(`渲染进程退出：${JSON.stringify(details)}`);
	});
	mainWindow.webContents.on('console-message', (event, level, message) => {
		if (level >= 2) clientLog(`[renderer] ${String(message).slice(0, 300)}`);
	});
	mainWindow.on('closed', () => {
		mainWindow = null;
	});
	// 站外链接一律用系统浏览器打开
	mainWindow.webContents.setWindowOpenHandler(({ url }) => {
		if (!/^https?:\/\/(127\.0\.0\.1|localhost)(:|\/)/i.test(url)) shell.openExternal(url);
		else mainWindow.loadURL(url);
		return { action: 'deny' };
	});
}

function notifyTrayOnce() {
	if (readPrefs().trayHintShown) return;
	writePrefs({ trayHintShown: true });
	try {
		tray?.displayBalloon({
			title: 'ReAgent 仍在后台运行',
			content: '窗口已收进托盘，服务继续运行；右键托盘图标可退出。',
			iconType: 'info',
		});
	} catch {}
}

function showMain() {
	if (!mainWindow) createWindow();
	if (mainWindow.isMinimized()) mainWindow.restore();
	mainWindow.show();
	mainWindow.focus();
}

function trustCertificate() {
	const cer = path.join(root, 'app', 'ssl', 'reagent-ca.cer');
	if (!fs.existsSync(cer)) {
		dialog.showMessageBox({ type: 'error', message: '找不到证书文件', detail: cer });
		return;
	}
	// certutil 会弹 Windows 自己的确认框（这是系统要求，无法静默）
	// certutil 是控制台程序，windowsHide 只隐藏它自己的黑框；证书确认框是系统 GUI，照常弹出
	const child = spawn('certutil.exe', ['-user', '-addstore', 'Root', cer], {
		stdio: 'ignore',
		windowsHide: true,
	});
	child.on('error', (e) => dialog.showMessageBox({ type: 'error', message: '无法启动 certutil', detail: String(e.message || e) }));
	child.on('exit', (code) => {
		dialog.showMessageBox({
			type: code === 0 ? 'info' : 'warning',
			message: code === 0 ? '证书已信任，浏览器不再提示不安全' : '证书未安装（可能点了「否」）',
			detail: code === 0 ? '如仍有提示，请完全退出浏览器再打开。' : '可以再次点击托盘菜单里的这一项重试。',
			buttons: ['好'],
		});
	});
}

// ---- 在线升级（全量 exe，后台静默下载，下载完提示） -------------------------
const UPDATE_CHECK_MS = 6 * 60 * 60 * 1000;      // 6 小时检查一次
const UPDATE_FIRST_DELAY_MS = 30 * 1000;         // 启动 30 秒后再查
let trayMenuRebuild = null;
let updateTimer = null;

function updateState() {
	try {
		return JSON.parse(fs.readFileSync(path.join(dataDir, 'update.json'), 'utf8'));
	} catch {
		return {};
	}
}

function updateReady() {
	const state = updateState();
	const downloaded = state.downloaded;
	if (!downloaded || !downloaded.file || !downloaded.version) return null;
	if (!fs.existsSync(downloaded.file)) return null;
	return downloaded;
}

function runUpdateAgent(args, { capture = false } = {}) {
	const script = path.join(root, 'bin', 'update-agent.mjs');
	if (!fs.existsSync(script)) return null;
	if (capture) {
		const r = spawnSync(nodeExe, [script, ...args], { cwd: root, env: childEnv, encoding: 'utf8', timeout: 120000, windowsHide: true });
		return r;
	}
	const child = spawn(nodeExe, [script, ...args], { cwd: root, env: childEnv, detached: true, stdio: 'ignore', windowsHide: true });
	child.unref();
	return child;
}

function tunnelStatus() {
	try {
		return JSON.parse(fs.readFileSync(path.join(dataDir, 'tunnel-status.json'), 'utf8'));
	} catch {
		return {};
	}
}

function runTunnelRepair() {
	const script = path.join(root, 'bin', 'tunnel.mjs');
	if (!fs.existsSync(script)) {
		dialog.showMessageBox({ type: 'error', message: '缺少 bin/tunnel.mjs', detail: '安装不完整，请重新安装 ReAgent。' });
		return;
	}
	clientLog('开始修复隧道组件（tunnel.mjs --repair）');
	const r = spawnSync(nodeExe, [script, '--repair'], { cwd: root, env: childEnv, encoding: 'utf8', timeout: 180000, windowsHide: true });
	const out = `${(r.stdout || '').trim()}
${(r.stderr || '').trim()}`.trim();
	clientLog('修复隧道输出：' + out.slice(0, 800));
	const status = tunnelStatus();
	if (status.ok) {
		dialog.showMessageBox({ type: 'info', message: '隧道已恢复', detail: `公网地址：${status.url || '（未知）'}`, buttons: ['好'] });
	} else {
		dialog.showMessageBox({
			type: 'warning',
			message: '隧道仍未恢复',
			detail: `${status.reason || out || '未知原因'}

常见原因：安全软件（360/火绒/Defender）把 bin\frpc.exe 隔离了。
请把安装目录加入白名单后，再点一次「修复隧道」。`,
			buttons: ['好'],
		});
	}
	trayMenuRebuild?.();
}

let tunnelNotified = false;
function checkTunnelHealth() {
	const status = tunnelStatus();
	if (status.needsRepair && !tunnelNotified) {
		tunnelNotified = true;
		clientLog('检测到隧道组件缺失：' + (status.reason || ''));
		try {
			tray?.displayBalloon({
				title: '公网访问不可用',
				content: '隧道程序（frpc.exe）缺失，可能被安全软件隔离了。右键托盘图标选「修复隧道」即可自动恢复。',
				iconType: 'warning',
			});
		} catch {}
		trayMenuRebuild?.();
	}
}

function scheduleUpdateCheck() {
	const prefs = readPrefs();
	if (prefs.updateDisabled) return;
	setTimeout(() => {
		runUpdateAgent(['--auto']);
		pollUpdateReady();
	}, UPDATE_FIRST_DELAY_MS);
	if (updateTimer) clearInterval(updateTimer);
	updateTimer = setInterval(() => {
		const p = readPrefs();
		if (p.updateDisabled) return;
		runUpdateAgent(['--auto']);
		pollUpdateReady();
	}, UPDATE_CHECK_MS);
}

let updatePollTimer = null;
function pollUpdateReady() {
	if (updatePollTimer) return;
	let ticks = 0;
	updatePollTimer = setInterval(() => {
		ticks += 1;
		const ready = updateReady();
		if (ready) {
			clearInterval(updatePollTimer);
			updatePollTimer = null;
			onUpdateReady(ready);
			return;
		}
		if (ticks > 720) {          // 最长轮询 2 小时（大文件慢速下载）
			clearInterval(updatePollTimer);
			updatePollTimer = null;
		}
	}, 10_000);
}

function onUpdateReady(ready) {
	const prefs = readPrefs();
	if (prefs.notifiedUpdateVersion === ready.version) return;
	writePrefs({ notifiedUpdateVersion: ready.version });
	clientLog(`新版本已下载完成：${ready.version}`);
	try {
		tray?.displayBalloon({
			title: `ReAgent ${ready.version} 已可升级`,
			content: '安装包已在后台下载完成，点击托盘图标即可升级（不会影响正在进行的对话）。',
			iconType: 'info',
		});
	} catch {}
	trayMenuRebuild?.();
}

async function promptUpgrade() {
	const ready = updateReady();
	if (!ready) {
		const check = await dialog.showMessageBox({
			type: 'info',
			message: '暂无可用更新',
			detail: '已是最新版本，或还没检查到新版本（每 6 小时自动检查一次）。现在立即检查吗？',
			buttons: ['立即检查', '取消'],
			defaultId: 0,
			cancelId: 1,
		});
		if (check.response !== 0) return;
		runUpdateAgent(['--auto']);
		dialog.showMessageBox({ type: 'info', message: '已开始检查更新', detail: '下载完成后会提示你。', buttons: ['好'] });
		return;
	}

	const state = updateState();
	const notes = String(state.latest?.notes || '').slice(0, 800);
	const choice = await dialog.showMessageBox({
		type: 'info',
		title: '发现新版本',
		message: `ReAgent ${ready.version} 已下载完成`,
		detail: `${notes ? notes + '\n\n' : ''}升级会重启工作台（会话与数据保留），大约需要 2~5 分钟。`,
		buttons: ['立即升级', '稍后再说', '跳过此版本'],
		defaultId: 0,
		cancelId: 1,
	});
	if (choice.response === 2) {
		writePrefs({ skipVersion: ready.version });
		clientLog(`用户跳过版本 ${ready.version}`);
		return;
	}
	if (choice.response !== 0) return;

	clientLog(`用户确认升级到 ${ready.version}，开始静默安装`);
	quitting = true;
	if (mainWindow) mainWindow.hide();
	try {
		tray?.displayBalloon({ title: '正在升级', content: '安装完成后 ReAgent 会自动重新打开。', iconType: 'info' });
	} catch {}
	runUpdateAgent(['--apply'], { capture: true });
	// 安装器会结束本进程；留一点时间给它接管
	setTimeout(() => app.quit(), 15000);
}


function gatewayState() {
	try {
		return JSON.parse(fs.readFileSync(path.join(dataDir, 'gateway.json'), 'utf8'));
	} catch {
		return null;
	}
}

function ensureTunnel() {
	const script = path.join(root, 'bin', 'tunnel.mjs');
	if (!fs.existsSync(script)) return;
	const child = spawn(nodeExe, [script, '--daemon'], {
		cwd: root,
		env: childEnv,
		stdio: 'ignore',
		windowsHide: true,
	});
	child.unref();
	clientLog('已启动公网隧道守护（tunnel.mjs --daemon）');
}

function openLog() {
	const target = fs.existsSync(startLog) ? startLog : webLog;
	if (!fs.existsSync(target)) {
		shell.openPath(dataDir);
		return;
	}
	shell.openPath(target);
}

function buildTray() {
	const image = fs.existsSync(iconPath) ? nativeImage.createFromPath(iconPath) : nativeImage.createEmpty();
	tray = new Tray(image.isEmpty() ? nativeImage.createEmpty() : image.resize({ width: 16, height: 16 }));
	tray.setToolTip('ReAgent 工作台');
	const rebuild = () => {
		trayMenuRebuild = rebuild;
		const login = app.getLoginItemSettings().openAtLogin;
		tray.setContextMenu(
			Menu.buildFromTemplate([
				{ label: '打开工作台', click: showMain },
				{ type: 'separator' },
				{ label: '打开数据目录', click: () => shell.openPath(dataDir) },
				{ label: '查看日志', click: openLog },
				{
					label: (() => {
						const state = gatewayState();
						return state && state.url ? `公网地址：${state.url}` : '公网地址：未连接';
					})(),
					click: async () => {
						const state = gatewayState();
						if (!state || !state.url) {
							const retry = await dialog.showMessageBox({
								type: 'info',
								message: '还没有公网地址',
								detail: '需要先完成授权，并确保云网关可达（bin\tunnel.mjs --status 可查日志）。现在重试连接吗？',
								buttons: ['重试连接', '取消'],
								defaultId: 0,
								cancelId: 1,
							});
							if (retry.response === 0) {
								ensureTunnel();
								await delay(6000);
								const after = gatewayState();
								if (after && after.url) dialog.showMessageBox({ type: 'info', message: '公网地址', detail: after.url, buttons: ['好'] });
							}
							return;
						}
						try {
							clipboard.writeText(state.url);
						} catch {}
						dialog.showMessageBox({ type: 'info', message: '公网地址（已复制）', detail: state.url + '\n\n手机 App 扫码或直接填这个地址', buttons: ['好'] });
					},
				},
				{
					label: '信任本机证书（去掉浏览器安全提示）',
					click: () => trustCertificate(),
				},
				{ type: 'separator' },
				(() => {
					const ready = updateReady();
					return ready
						? { label: `升级到 ${ready.version}（已下载）`, click: () => promptUpgrade() }
						: { label: '检查更新', click: () => promptUpgrade() };
				})(),
				(() => {
					const status = tunnelStatus();
					if (status.needsRepair) return { label: '修复隧道（自动下载 frpc）', click: () => runTunnelRepair() };
					return { label: '检查公网隧道', click: () => { checkTunnelHealth(); runTunnelRepair(); } };
				})(),
				{
					label: '重启服务',
					click: async () => {
						const ok = await dialog.showMessageBox({
							type: 'question',
							buttons: ['重启', '取消'],
							defaultId: 0,
							cancelId: 1,
							message: '重启工作台服务？',
							detail: '正在进行的对话可能会中断，服务重启后窗口会自动刷新。',
						});
						if (ok.response !== 0) return;
						await runCmdScript('server-stop.cmd', [], { wait: true, timeoutMs: 90000 });
						runCmdScript('server-start.cmd');
						const deadline = Date.now() + 180000;
						while (Date.now() < deadline) {
							await delay(1000);
							if (await health()) break;
						}
						await ensureModelService(() => {});
						ensureTunnel();
						if (mainWindow) mainWindow.loadURL(baseUrl);
					},
				},
				{ type: 'separator' },
				{
					label: '开机自动启动',
					type: 'checkbox',
					checked: login,
					click: (item) => {
						app.setLoginItemSettings({
							openAtLogin: item.checked,
							path: process.env.PORTABLE_EXECUTABLE_FILE || process.execPath,
							args: ['--hidden'],
						});
						writePrefs({ autostart: item.checked });
						rebuild();
					},
				},
				{ type: 'separator' },
				{
					label: '退出',
					click: async () => {
						quitting = true;
						const ok = await dialog.showMessageBox({
							type: 'question',
							buttons: ['退出并停止服务', '只退出窗口', '取消'],
							defaultId: 0,
							cancelId: 2,
							message: '退出 ReAgent 客户端',
							detail: '「退出并停止服务」会关闭工作台后台（桌面快捷方式需要重新启动）；「只退出窗口」后台服务继续运行，可从浏览器访问。',
						});
						if (ok.response === 2) {
							quitting = false;
							return;
						}
						if (ok.response === 0) await runCmdScript('server-stop.cmd', [], { wait: true, timeoutMs: 90000 });
						app.quit();
					},
				},
			]),
		);
	};
	rebuild();
	tray.on('double-click', showMain);
	tray.on('click', showMain);
}

async function boot() {
	createSplash();
	splashStatus('正在检查工作台服务…');
	let ok = false;
	let error = null;
	try {
		ok = await ensureServer(splashStatus);
	} catch (e) {
		error = e;
	}
	if (!ok) {
		splashWindow?.close();
		const detail = error ? String(error.message || error) : tail(startLog) || tail(webLog) || '（没有日志）';
		await dialog.showMessageBox({
			type: 'error',
			message: '工作台服务没能启动',
			detail: `数据目录：${dataDir}\n\n${detail}\n\n常见原因：安全软件拦截了内置运行时、8787 端口被其他程序占用。\n可把安装目录加入信任区后重试。`,
			buttons: ['退出'],
		});
		quitting = true;
		app.quit();
		return;
	}

	createWindow();
	// 先把窗口显示出来再加载页面：以前是 await loadURL 之后才 show，
	// 一旦 loadURL 卡住（不走 resolve 也不 reject），就会「进程在、没有任何窗口」。
	if (!startHidden) showMain();
	clientLog('窗口已创建');
	try {
		await Promise.race([
			mainWindow.loadURL(baseUrl),
			delay(20000).then(() => { throw new Error('页面加载超时 20s'); }),
		]);
		clientLog('页面加载完成');
	} catch (error) {
		clientLog('页面加载失败: ' + (error instanceof Error ? error.message : String(error)));
	}
	splashWindow?.close();
	splashWindow = null;
	showMain();
	buildTray();
	ensureTunnel();
	scheduleUpdateCheck();
	setTimeout(checkTunnelHealth, 20 * 1000);
	setInterval(checkTunnelHealth, 60 * 1000);
	clientLog('boot 完成');
}

const gotSingleInstanceLock = app.requestSingleInstanceLock();
if (instanceAliveInMySession()) {
	clientLog(`本会话（${SESSION_KEY}）已有实例在运行，本进程退出并把窗口交给它`);
	app.quit();
} else {
	if (!gotSingleInstanceLock)
		clientLog(`单实例锁被其它会话的实例占用（本会话 ${SESSION_KEY}），本会话单独运行`);
	registerInstance();
	app.on('will-quit', unregisterInstance);
	app.on('second-instance', () => showMain());
	app.on('certificate-error', (event, webContents, url, error, certificate, callback) => {
		if (/^https:\/\/(127\.0\.0\.1|localhost)(:|\/)/i.test(url)) {
			event.preventDefault();
			callback(true);
			return;
		}
		callback(false);
	});
	app.on('window-all-closed', () => {
		if (process.platform !== 'darwin' && quitting) app.quit();
	});
	app.on('before-quit', () => {
		quitting = true;
	});
	/**
 * 关键：WebSocket 的 TLS 校验不会触发 app 的 'certificate-error' 事件，
 * 自签名证书没被系统信任时，页面能打开但 wss://127.0.0.1:8787 一直被拒，
 * 前端就会不停弹「会话连接已断开，历史尚未加载，正在重连」。
 * 这里在证书校验层只放行本机地址，其它域名仍走 Chromium 默认校验。
 */
function installLocalCertBypass() {
	try {
		session.defaultSession.setCertificateVerifyProc((request, callback) => {
			const host = String(request.hostname || '').toLowerCase();
			if (host === '127.0.0.1' || host === 'localhost' || host === '::1' || host === '[::1]') {
				callback(0); // 0 = 认为证书有效
				return;
			}
			callback(-3); // -3 = 使用 Chromium 默认校验结果
		});
		clientLog('已启用本机证书放行（含 WebSocket）');
	} catch (e) {
		clientLog('证书放行设置失败：' + (e && e.message ? e.message : String(e)));
	}
}

app.whenReady().then(() => {
		installLocalCertBypass();
		try {
			Menu.setApplicationMenu(
				Menu.buildFromTemplate([
					{
						label: '文件',
						submenu: [
							{ label: '打开数据目录', click: () => shell.openPath(dataDir) },
							{ label: '查看日志', click: openLog },
							{ type: 'separator' },
							{ label: '退出', role: 'quit' },
						],
					},
					{ label: '视图', submenu: [{ role: 'reload' }, { role: 'forceReload' }, { role: 'toggleDevTools' }, { type: 'separator' }, { role: 'resetZoom' }, { role: 'zoomIn' }, { role: 'zoomOut' }, { type: 'separator' }, { role: 'togglefullscreen' }] },
					{
						label: '帮助',
						submenu: [
							{ label: '打开工作台地址（浏览器）', click: () => shell.openExternal(baseUrl) },
							{
								label: '关于 ReAgent',
								click: () =>
									dialog.showMessageBox({
										type: 'info',
										message: 'ReAgent 智能体工作台',
										detail: `客户端版本：${app.getVersion()}\n工作台地址：${baseUrl}\n数据目录：${dataDir}`,
										buttons: ['好'],
									}),
							},
						],
					},
				]),
			);
		} catch {}
		boot().catch((error) => {
			clientLog('boot 异常: ' + (error && error.stack ? error.stack : String(error)));
			dialog.showErrorBox('ReAgent 启动异常', String((error && error.message) || error));
		});
	});
}
