/**
 * pi CLI 垫片（兼容应用本体固定的启动参数）
 *
 * 背景：
 *   应用本体启动 agent 时固定传：
 *     --no-approve --no-context-files --no-mcp --mcp <数据目录>\config\mcp
 *     --no-skills --skill <dir>… --workflow <dir> --mode json --model <provider>/<model>
 *   pi 1.4.x 用 `--mcp <目录>` 指定 MCP 配置目录；
 *   pi 1.6.x **删除了这个参数**（改为读 `$PI_CODING_AGENT_DIR/mcp.json` 与项目 `.pi/mcp.json`），
 *   并且 1.6.x 的 `--no-mcp` 会彻底关闭内置 MCP。
 *
 * 本垫片做的事：
 *   1. 把 `--mcp <目录>` 从参数里摘掉，改为把该目录下的 mcp.json 同步到
 *      `$PI_CODING_AGENT_DIR/mcp.json`（1.6.x 的全局 MCP 配置位置），内容没变则不重写；
 *   2. 有可用 mcp.json 时丢掉 `--no-mcp`（否则 1.6.x 会禁用 MCP）；
 *   3. 丢掉 1.4/1.6 都不认的 `--workflow <目录>`（只告警，不影响功能）；
 *   4. 其余参数原样透传给真正的 pi CLI，退出码原样返回。
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '..');
const cli = path.join(
	root,
	'runtime',
	'pi',
	'node_modules',
	'@earendil-works',
	'pi-coding-agent',
	'dist',
	'bundle',
	'cli.js',
);

function agentDir() {
	const fromEnv = (process.env.PI_CODING_AGENT_DIR || '').trim();
	if (fromEnv) return fromEnv;
	return path.join(os.homedir(), '.pi', 'agent');
}

/** 把 <mcpDir>/mcp.json 同步到 agent 目录；返回是否可用 */
function installMcpConfig(mcpDir) {
	if (!mcpDir) return false;
	const source = path.join(mcpDir, 'mcp.json');
	if (!fs.existsSync(source)) return false;
	let sourceText;
	try {
		sourceText = fs.readFileSync(source, 'utf8');
		JSON.parse(sourceText); // 非法 JSON 直接放弃，避免把 pi 带崩
	} catch {
		return false;
	}
	const target = path.join(agentDir(), 'mcp.json');
	try {
		const current = fs.existsSync(target) ? fs.readFileSync(target, 'utf8') : '';
		if (current !== sourceText) {
			fs.mkdirSync(path.dirname(target), { recursive: true });
			fs.writeFileSync(target, sourceText, { mode: 0o600 });
		}
		return true;
	} catch {
		return false;
	}
}

// ---- 参数整理 -------------------------------------------------------------
const rawArgs = process.argv.slice(2);
const args = [];
let mcpDir = null;
let sawNoMcp = false;

for (let i = 0; i < rawArgs.length; i += 1) {
	const arg = rawArgs[i];
	if (arg === '--mcp') {
		mcpDir = rawArgs[i + 1] ?? null;
		i += 1;
		continue;
	}
	if (arg.startsWith('--mcp=')) {
		mcpDir = arg.slice('--mcp='.length);
		continue;
	}
	if (arg === '--workflow') {
		i += 1; // 1.4/1.6 都不支持，连带值一起丢
		continue;
	}
	if (arg.startsWith('--workflow=')) continue;
	if (arg === '--no-mcp') {
		sawNoMcp = true;
		continue;
	}
	args.push(arg);
}

const mcpReady = installMcpConfig(mcpDir);
if (sawNoMcp && !mcpReady) args.unshift('--no-mcp');

if (!fs.existsSync(cli)) {
	process.stderr.write(`pi 垫片：找不到 pi CLI：${cli}\n`);
	process.exit(1);
}

const child = spawn(process.execPath, [cli, ...args], {
	stdio: 'inherit',
	windowsHide: true,
	env: process.env,
});
child.on('error', (error) => {
	process.stderr.write(`pi 垫片：启动 pi 失败：${error instanceof Error ? error.message : String(error)}\n`);
	process.exit(1);
});
child.on('exit', (code, signal) => {
	if (signal) process.kill(process.pid, signal);
	else process.exit(code ?? 0);
});
