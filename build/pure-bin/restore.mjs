/**
 * ReAgent 数据恢复（重装后把备份的数据导回工作台）
 *
 * 用法：
 *   node restore.mjs                 交互式（列出备份、选择、恢复）
 *   node restore.mjs --zip <路径>    直接恢复指定备份
 *   node restore.mjs --list          只列出可用备份
 *
 * 恢复逻辑（服务端尚未启动时执行）：
 *   1. 备份包里的 data/ 整个解到数据目录（保留旧数据到 data.before-restore-<时间>）
 *   2. 重新签发一个登录会话（备份里的会话已过期/不匹配），
 *      并把登录 Cookie 写进「打开工作台」用的引导地址里，用户打开即已登录
 *
 * 依赖：内置 Node.js 22（node:zlib 无 zip 能力，所以这里用系统 tar）
 *   Windows 10 1803+ 自带 bsdtar，能直接解 .zip。
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { createRequire } from 'node:module';
import readline from 'node:readline';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const SELF = fileURLToPath(import.meta.url);
const require = createRequire(import.meta.url);
const ROOT = process.env.REAGENT_ROOT || path.resolve(path.dirname(SELF), '..');
const DATA_DIR = process.env.REAGENT_WEB_DATA_DIR || path.join(process.env.LOCALAPPDATA || os.homedir(), 'Reagent', 'data');
const WEB_PORT = Number(process.env.WEB_PORT || 8787);
const COOKIE_NAME = 'reagent_web_session';

const TAR = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'tar.exe');

function out(line = '') {
	process.stdout.write(line + '\r\n');
}

/** 列出候选备份：数据目录旁边、桌面、下载、文档里的 reagent-data-*.zip，以及 users 目录下的 */
function listBackups() {
	const roots = [
		path.dirname(DATA_DIR),
		path.join(os.homedir(), 'Desktop'),
		path.join(os.homedir(), 'Downloads'),
		path.join(os.homedir(), 'Documents'),
		'D:\\',
		'E:\\',
		'F:\\',
	];
	const seen = new Set();
	const found = [];
	const scan = (dir, depth) => {
		let items = [];
		try {
			items = fs.readdirSync(dir, { withFileTypes: true });
		} catch {
			return;
		}
		for (const it of items) {
			const full = path.join(dir, it.name);
			if (it.isFile() && /^reagent-data.*\.zip$/i.test(it.name)) {
				if (seen.has(full)) continue;
				seen.add(full);
				let size = 0;
				try {
					size = fs.statSync(full).size;
				} catch {}
				found.push({ path: full, size, mtime: (() => { try { return fs.statSync(full).mtime; } catch { return new Date(0); } })() });
			} else if (it.isDirectory() && depth > 0 && /^reagent/i.test(it.name)) {
				scan(full, depth - 1);
			}
		}
	};
	for (const r of roots) scan(r, 1);
	return found.sort((a, b) => b.mtime - a.mtime);
}

function ask(question, fallback = '') {
	const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
	return new Promise((resolve) => rl.question(question, (ans) => {
		rl.close();
		resolve((ans || '').trim() || fallback);
	}));
}

function humanSize(n) {
	if (n > 1024 * 1024 * 1024) return (n / 1024 / 1024 / 1024).toFixed(2) + ' GB';
	if (n > 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + ' MB';
	if (n > 1024) return (n / 1024).toFixed(0) + ' KB';
	return n + ' B';
}

/** 检查备份包结构：必须包含 data/web.db */
function inspect(zipPath) {
	if (!fs.existsSync(TAR)) return { ok: false, reason: '系统缺少 tar.exe（需要 Windows 10 1803 及以上）' };
	const r = spawnSync(TAR, ['-tf', zipPath], { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
	if (r.status !== 0) return { ok: false, reason: '无法读取备份文件：' + (r.stderr || '').slice(0, 200) };
	const lines = String(r.stdout || '').split(/\r?\n/).filter(Boolean);
	const top = new Set(lines.map((l) => l.split(/[\\/]/)[0]).filter(Boolean));
	const hasData = lines.some((l) => /(^|[\\/])data[\\/]web\.db$/i.test(l));
	return { ok: hasData, entries: lines.length, top: [...top], reason: hasData ? '' : '备份包里没有 data/web.db，不是有效的数据备份' };
}

function extractInto(zipPath, destDir) {
	fs.mkdirSync(destDir, { recursive: true });
	const r = spawnSync(TAR, ['-xf', zipPath, '-C', destDir], { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
	if (r.status !== 0) throw new Error('解压失败：' + (r.stderr || '').slice(0, 300));
}

/** 服务是否在跑（在跑时不能替换数据库） */
function webRunning() {
	const r = spawnSync('cmd', ['/c', `netstat -ano -p TCP | findstr /C:":${WEB_PORT} " | findstr /I LISTENING`], { encoding: 'utf8' });
	return r.status === 0;
}

function stopService() {
	const stop = path.join(ROOT, 'bin', 'server-stop.cmd');
	if (fs.existsSync(stop)) spawnSync('cmd', ['/c', stop], { stdio: 'ignore', timeout: 120000 });
	// 兜底：按端口杀
	for (let i = 0; i < 10; i += 1) {
		if (!webRunning()) return true;
		spawnSync('cmd', ['/c', `for /f "tokens=5" %p in ('netstat -ano -p TCP ^| findstr /C:":${WEB_PORT} " ^| findstr /I LISTENING') do taskkill /F /PID %p /T`], { stdio: 'ignore' });
		spawnSync('cmd', ['/c', 'ping -n 2 127.0.0.1 >nul']);
	}
	return !webRunning();
}

/** 恢复后重新签发登录会话，并返回可直接登录的地址 */
function issueSession(dataDir) {
	const dbPath = path.join(dataDir, 'web.db');
	if (!fs.existsSync(dbPath)) return null;
	let DatabaseSync;
	try {
		({ DatabaseSync } = require('node:sqlite'));
	} catch {
		return null;
	}
	if (!DatabaseSync) return null;
	const db = new DatabaseSync(dbPath);
	try {
		const admin = db.prepare("SELECT id, username FROM users WHERE role = 'admin' ORDER BY is_default_admin DESC, created_at ASC LIMIT 1").get();
		if (!admin) return null;
		const token = crypto.randomBytes(32).toString('hex');
		const expires = new Date(Date.now() + 7 * 24 * 3600 * 1000).toISOString();
		const now = new Date().toISOString();
		db.prepare('INSERT OR REPLACE INTO auth_sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)')
			.run(token, admin.id, expires, now);
		return { token, username: admin.username };
	} finally {
		db.close();
	}
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
	const args = process.argv.slice(2);
	const argZip = args.includes('--zip') ? args[args.indexOf('--zip') + 1] : '';
	const listOnly = args.includes('--list');

	out('============================================================');
	out(' ReAgent 数据恢复');
	out('============================================================');
	out(' 数据目录：' + DATA_DIR);
	out('');

	const backups = listBackups();
	if (!backups.length) {
		out('没有找到数据备份包（reagent-data-*.zip）。');
		out('如果备份在其它位置，请把备份包放到桌面或下载文件夹后重新运行本程序。');
		out('');
		if (!listOnly) await ask('按回车键退出...');
		return 1;
	}

	out('找到以下备份：');
	backups.slice(0, 20).forEach((b, i) => {
		out(`  [${i + 1}] ${b.path}`);
		out(`      ${humanSize(b.size)}    ${b.mtime.toLocaleString()}`);
	});
	out('');

	let chosen = argZip;
	if (!chosen) {
		if (listOnly) return 0;
		const ans = await ask(`请选择要恢复的备份 [1-${Math.min(20, backups.length)}]，直接回车取消：`);
		if (!ans) return 0;
		const idx = Number(ans);
		if (!Number.isInteger(idx) || idx < 1 || idx > Math.min(20, backups.length)) {
			out('输入无效，已取消。');
			await ask('按回车键退出...');
			return 1;
		}
		chosen = backups[idx - 1].path;
	}

	out('检查备份包：' + chosen);
	const info = inspect(chosen);
	if (!info.ok) {
		out('  × ' + info.reason);
		await ask('按回车键退出...');
		return 1;
	}
	out(`  √ 有效备份（${info.entries} 个条目）`);

	out('');
	out('即将把备份里的数据恢复到：' + DATA_DIR);
	out('现有数据会先被移动到：' + DATA_DIR + '.before-restore-<时间>');
	const confirm = args.includes('--yes') ? 'y' : await ask('确认恢复？输入 y 继续：');
	if (!/^y(es)?$/i.test(confirm)) {
		out('已取消。');
		return 0;
	}

	// 1) 停服务
	out('');
	out('停止工作台服务 ...');
	if (!stopService()) {
		out('  × 服务仍在运行，请先手动停止后重试（开始菜单 → 停止服务）。');
		await ask('按回车键退出...');
		return 1;
	}

	// 2) 解压到临时目录
	const tmp = path.join(os.tmpdir(), 'reagent-restore-' + Date.now());
	out('解压备份 ...');
	try {
		extractInto(chosen, tmp);
	} catch (error) {
		out('  × ' + (error instanceof Error ? error.message : String(error)));
		await ask('按回车键退出...');
		return 1;
	}
	const src = path.join(tmp, 'data');
	if (!fs.existsSync(src)) {
		out('  × 备份包内未找到 data 目录');
		await ask('按回车键退出...');
		return 1;
	}

	// 3) 旧数据挪走，新数据就位
	const backupOld = DATA_DIR + '.before-restore-' + new Date().toISOString().replace(/[:.]/g, '-');
	if (fs.existsSync(DATA_DIR)) {
		out('保留现有数据到 ' + backupOld);
		try {
			fs.renameSync(DATA_DIR, backupOld);
		} catch {
			fs.cpSync(DATA_DIR, backupOld, { recursive: true });
			fs.rmSync(DATA_DIR, { recursive: true, force: true });
		}
	}
	fs.mkdirSync(path.dirname(DATA_DIR), { recursive: true });
	fs.renameSync(src, DATA_DIR);
	fs.rmSync(tmp, { recursive: true, force: true });
	out('  √ 数据已恢复');

	// 4) 重新签发登录会话
	const session = issueSession(DATA_DIR);
	if (session) out(`  √ 已重新签发登录会话（管理员：${session.username}）`);

	// 5) 提示
	out('');
	out('恢复完成。');
	if (session) {
		out('请用下面的地址打开工作台（已带登录凭据，打开即是登录状态）：');
		out(`  https://127.0.0.1:${WEB_PORT}/?t=${session.token}`);
	} else {
		out(`请打开工作台并用原来的管理员账号登录：https://127.0.0.1:${WEB_PORT}/`);
	}
	out('');
	out('（数据目录里的旧数据仍保留在 ' + backupOld + '，确认没问题后可自行删除）');
	if (!args.includes('--yes')) await ask('按回车键退出...');
	return 0;
}

main().then((code) => process.exit(code || 0)).catch((error) => {
	out('恢复失败：' + (error instanceof Error ? error.message : String(error)));
	process.exit(1);
});
