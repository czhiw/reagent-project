/**
 * 每日签到自动化的计划任务管理（无需用户点击）
 *
 * 目标：用户只要在 CodeBuddy 桌面端/插件里登录过（凭据文件存在），
 *       每天到点由 Windows 任务计划程序静默跑一次 signin.py，
 *       自动领取积分；没登录就静默跳过（signin.py 返回 NO_AUTH）。
 *
 * 注册两个任务：
 *   ReAgent-WorkBuddy-Signin      每天 09:00      -> workbuddy-signin.cmd auto
 *   ReAgent-WorkBuddy-GrowthPoll  每 4 小时(01:05 起) -> workbuddy-signin.cmd auto-poll
 *   两者都 StartWhenAvailable：关机/睡眠错过也会在下次开机后补跑。
 *
 * 用法（由 bin\workbuddy-signin.cmd / server-start.cmd / 安装器调用）：
 *   node signin-task.mjs --ensure        不存在才创建（幂等，启动时用）
 *   node signin-task.mjs --force         重新创建（安装/升级时用）
 *   node signin-task.mjs --remove        删除两个任务
 *   node signin-task.mjs --status        打印状态
 *   node signin-task.mjs --dry-run       只打印将要注册的 XML，不落任务
 *
 * 逃生开关：REAGENT_SIGNIN_AUTOTASK=0 时全部动作转为无操作。
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const SELF = fileURLToPath(import.meta.url);
const ROOT = process.env.REAGENT_ROOT || path.resolve(path.dirname(SELF), '..');
const DATA = process.env.REAGENT_WEB_DATA_DIR || path.join(os.homedir(), 'AppData', 'Local', 'Reagent', 'data');
const SIGNIN = path.join(ROOT, 'tools', 'workbuddy-auto-signin', 'signin.py');
const WRAPPER = path.join(ROOT, 'bin', 'workbuddy-signin.cmd');
const LOG_DIR = path.join(DATA, 'logs');
const LOG = path.join(LOG_DIR, 'signin-task.log');

const T_SIGNIN = 'ReAgent-WorkBuddy-Signin';
const T_POLL = 'ReAgent-WorkBuddy-GrowthPoll';

const argv = process.argv.slice(2);
const MODE = argv.includes('--remove') ? 'remove'
	: argv.includes('--status') ? 'status'
	: argv.includes('--dry-run') ? 'dry-run'
	: argv.includes('--force') ? 'force'
	: 'ensure';

function localStamp() {
	const d = new Date();
	const p = (n) => String(n).padStart(2, '0');
	return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ` +
		`${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

function log(msg) {
	const line = `[${localStamp()}] ${msg}`;
	try {
		fs.mkdirSync(LOG_DIR, { recursive: true });
		fs.appendFileSync(LOG, line + '\r\n');
	} catch {}
	if (argv.includes('--verbose') || MODE === 'status' || MODE === 'dry-run') console.log(line);
}

function esc(s) {
	return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
		.replace(/"/g, '&quot;');
}

function localTime(hhmm) {
	const d = new Date();
	const [h, m] = hhmm.split(':').map(Number);
	const p = (n) => String(n).padStart(2, '0');
	return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(h)}:${p(m)}:00`;
}

function taskXml({ name, cmdArgs, trigger, limit }) {
	const user = `${process.env.USERDOMAIN || os.hostname()}\\${process.env.USERNAME || os.userInfo().username}`;
	return `<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>ReAgent 每日自动签到（${name}）——用户登录 CodeBuddy 后每天静默领取积分</Description>
    <URI>\\${esc(name)}</URI>
  </RegistrationInfo>
  <Triggers>
${trigger}
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>${esc(user)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>true</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>${limit}</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>cmd.exe</Command>
      <Arguments>/c "${esc(WRAPPER)}" ${esc(cmdArgs)}</Arguments>
    </Exec>
  </Actions>
</Task>
`;
}

const DAILY = (at) => `    <CalendarTrigger>
      <StartBoundary>${localTime(at)}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay>
        <DaysInterval>1</DaysInterval>
      </ScheduleByDay>
    </CalendarTrigger>`;

const EVERY4H = (at) => `    <TimeTrigger>
      <Repetition>
        <Interval>PT4H</Interval>
        <Duration>P1D</Duration>
        <StopAtDurationEnd>false</StopAtDurationEnd>
      </Repetition>
      <StartBoundary>${localTime(at)}</StartBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>`;

const TASKS = [
	{ name: T_SIGNIN, cmdArgs: 'auto', trigger: DAILY('09:00'), limit: 'PT10M' },
	{ name: T_POLL, cmdArgs: 'auto-poll', trigger: EVERY4H('01:05'), limit: 'PT5M' },
];

function run(args) {
	// schtasks 在中文 Windows 上输出 GBK，Node 按 utf8 解会乱码
	const buf = execFileSync('schtasks.exe', args, { stdio: ['ignore', 'pipe', 'pipe'] });
	try {
		return new TextDecoder('gbk').decode(buf);
	} catch {
		return buf.toString('utf8');
	}
}

function exists(name) {
	try {
		run(['/Query', '/TN', name]);
		return true;
	} catch {
		return false;
	}
}

function ensureTask(t, force) {
	if (!force && exists(t.name)) {
		log(`已存在，跳过：${t.name}`);
		return 'exists';
	}
	const dir = path.join(os.tmpdir(), 'reagent-signin-task');
	fs.mkdirSync(dir, { recursive: true });
	const file = path.join(dir, `${t.name}.xml`);
	// schtasks /XML 需要 UTF-16LE BOM
	fs.writeFileSync(file, '\ufeff' + taskXml(t), 'utf16le');
	if (MODE === 'dry-run') {
		console.log(`\n===== ${t.name} -> ${file} =====\n` + taskXml(t));
		return 'dry';
	}
	try {
		run(['/Create', '/TN', t.name, '/XML', file, '/F']);
		log(`已注册计划任务：${t.name}`);
		return 'created';
	} catch (e) {
		log(`注册失败：${t.name} :: ${String(e.stderr || e.message).trim().slice(0, 300)}`);
		return 'failed';
	} finally {
		try { fs.unlinkSync(file); } catch {}
	}
}

function removeTask(name) {
	try {
		run(['/Delete', '/TN', name, '/F']);
		log(`已删除计划任务：${name}`);
		return 'removed';
	} catch {
		log(`不存在或删除失败：${name}`);
		return 'absent';
	}
}

function explainResult(raw) {
	const v = String(raw || '').trim();
	if (v === '' || v === '?') return '未知';
	const map = {
		'0': '成功',
		'267009': '正在运行',
		'267011': '尚未运行过',
		'267010': '任务被禁用',
		'267012': '任务没有计划',
		'267014': '任务已终止',
		'2147942402': '程序未找到（文件缺失）',
		'2147942403': '路径未找到',
		'2147942405': '拒绝访问',
	};
	return map[v] ? `${map[v]}（${v}）` : v;
}

function status() {
	for (const t of TASKS) {
		try {
			const out = run(['/Query', '/TN', t.name, '/V', '/FO', 'LIST']);
			const pick = (...keys) => {
				for (const k of keys) {
					const line = out.split(/\r?\n/).find((l) => l.trim().startsWith(k));
					if (line) return line.slice(line.indexOf(k) + k.length).replace(/^[:\s]+/, '').trim();
				}
				return '?';
			};
			const last = pick('上次结果', 'Last Result');
			console.log(`${t.name}: 已注册 | 下次运行 ${pick('下次运行时间', 'Next Run Time')} | 上次结果 ${explainResult(last)}`);
		} catch {
			console.log(`${t.name}: 未注册`);
		}
	}
}

function main() {
	if (process.env.REAGENT_SIGNIN_AUTOTASK === '0') {
		log('REAGENT_SIGNIN_AUTOTASK=0，跳过');
		return 0;
	}
	if (!fs.existsSync(SIGNIN) || !fs.existsSync(WRAPPER)) {
		log(`缺少签到脚本或启动器，跳过：${SIGNIN}`);
		return 0;
	}
	if (MODE === 'remove') {
		for (const t of TASKS) removeTask(t.name);
		return 0;
	}
	if (MODE === 'status') {
		status();
		return 0;
	}
	let failed = 0;
	for (const t of TASKS) {
		const r = ensureTask(t, MODE === 'force' || MODE === 'dry-run');
		if (r === 'failed') failed += 1;
	}
	return failed ? 1 : 0;
}

process.exitCode = main();
