/**
 * 对 reagent 应用本体做定制化补丁（构建期执行，作用于 build/stage/app）
 *
 *  1. 单文件上传上限默认 64MB -> 1024MB
 *  2. 企业名称默认值清空（保持空白）
 *  3. 服务端注入“授权网关”接口（无需登录即可读取机器码 / 上传授权文件 / 代理本地引导服务）
 *  4. dist/client/index.html 替换为“授权 → 初始化管理员 → 自动配置”一体化引导页
 *     （带 --no-model-service 时为“授权 → 初始化管理员 → 进入工作台”，不含模型自动配置；
 *       用于不含内置模型服务的安装包）
 *
 * 用法: node tools/patch-app.mjs [stageAppDir] [--no-model-service]
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const appDir = path.resolve(process.argv[2] || 'stage/app');
const serverPath = path.join(appDir, 'dist', 'server', 'index.js');
const indexPath = path.join(appDir, 'dist', 'client', 'index.html');

const NL = String.fromCharCode(10);
const NO_MODEL_SERVICE = process.argv.includes('--no-model-service') || process.env.REAGENT_NO_MODEL_SERVICE === '1';

/* ---------------------------------------------- 模型接入条款（构建期嵌入） */
const TERMS_FILE = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..', 'payload', 'terms', 'model-access-v1.2.md');
const TERMS_MD = fs.existsSync(TERMS_FILE) ? fs.readFileSync(TERMS_FILE, 'utf8') : '';
const TERMS_VERSION = (TERMS_MD.match(/\*\*版本：\s*(v?[0-9]+(?:\.[0-9]+)*)/) || [])[1] || 'v1.2';

function escapeHtml(text) {
	return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

// 极简 markdown → HTML（标题 / 粗体 / 列表 / 引用 / 段落）
function termsToHtml(md) {
	const lines = md.split(/\r?\n/);
	const out = [];
	let inList = false;
	const closeList = () => {
		if (inList) {
			out.push('</ul>');
			inList = false;
		}
	};
	for (const raw of lines) {
		const line = raw.trimEnd();
		if (!line.trim()) {
			closeList();
			continue;
		}
		if (/^---+$/.test(line.trim())) {
			closeList();
			out.push('<hr />');
			continue;
		}
		const h = line.match(/^(#{1,4})\s+(.*)$/);
		if (h) {
			closeList();
			const level = Math.min(6, h[1].length + 2);
			out.push(`<h${level}>${inline(h[2])}</h${level}>`);
			continue;
		}
		if (/^\s*[-*]\s+/.test(line)) {
			if (!inList) {
				out.push('<ul>');
				inList = true;
			}
			out.push(`<li>${inline(line.replace(/^\s*[-*]\s+/, ''))}</li>`);
			continue;
		}
		if (/^\s*>\s?/.test(line)) {
			closeList();
			out.push(`<blockquote>${inline(line.replace(/^\s*>\s?/, ''))}</blockquote>`);
			continue;
		}
		closeList();
		out.push(`<p>${inline(line)}</p>`);
	}
	closeList();
	return out.join(NL);

	function inline(text) {
		return escapeHtml(text).replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>');
	}
}

const TERMS_HTML = termsToHtml(TERMS_MD);


function readServer() {
	return fs.readFileSync(serverPath, 'utf8');
}
function writeServer(text) {
	fs.writeFileSync(serverPath, text);
}

/* ------------------------------------------------------------------ 1+2 */
function patchConstants() {
	let src = readServer();
	let touched = 0;

	// 1) 单文件上传上限默认值 64 → 1024（变量名随版本变化，用正则匹配对象字面量）
	const uploadRe = /\{singleFileUploadMb:64\}/;
	if (uploadRe.test(src)) {
		src = src.replace(uploadRe, '{singleFileUploadMb:1024}');
		touched++;
	} else if (!/\{singleFileUploadMb:1024\}/.test(src)) {
		throw new Error('未找到上传上限默认值，补丁失效');
	}

	// 2) 建表默认值同步
	src = src.replace(
		'resource_singleFileUploadLimit INTEGER NOT NULL DEFAULT 64',
		'resource_singleFileUploadLimit INTEGER NOT NULL DEFAULT 1024',
	);

	// 3) 企业名称默认值置空（变量名随版本变化，直接替换该字符串字面量）
	const companyEscaped = '"\\u6DF1\\u5733\\u5E02\\u701A\\u661F\\u4EBA\\u5DE5\\u667A\\u80FD\\u79D1\\u6280\\u6709\\u9650\\u516C\\u53F8"';
	const companyPlain = '"深圳市瀚星人工智能科技有限公司"';
	if (src.includes(companyEscaped)) {
		src = src.replace(companyEscaped, '""');
		touched++;
	} else if (src.includes(companyPlain)) {
		src = src.replace(companyPlain, '""');
		touched++;
	} else if (!/=""\s*;/.test(src) && !/=\s*""\s*,/.test(src)) {
		throw new Error('未找到企业名称默认值，补丁失效');
	}

	writeServer(src);
	console.log(`  [constants] 上传上限=1024MB，企业名称为空（${touched} 处变更）`);
}

/* ------------------------------------------------------------------- 3 */
// 注入到「授权路由」所在模块的网关接口。
// 说明：v20261103 起压缩变量名全变，注入代码不依赖 `be`/`fa`/`ht` 之类的别名，
//      fs/path/url 一律在 handler 内动态 import，数据目录从环境变量或 <root>/data 推导。
function buildGateCode(multerVar) {
	const BS = String.fromCharCode(92);
	const tmpl = `` + `e.get("/license/gate",async(s,i)=>{try{const fs=await import("node:fs"),path=await import("node:path"),url=await import("node:url");const dd=process.env.REAGENT_WEB_DATA_DIR||path.join(url.fileURLToPath(new URL("../..",import.meta.url)),"data");const a=r.licenseService.getState();const rd=(f)=>{try{const p=path.join(dd,f);if(!fs.existsSync(p))return null;const j=JSON.parse(fs.readFileSync(p,"utf8"));return j&&j.version?String(j.version):"unknown"}catch(e){return null}};i.setHeader("Cache-Control","no-store");i.json({status:a.status,machineCode:a.machineCode,message:a.message,onboarded:fs.existsSync(path.join(dd,"onboarding.done")),modelConsent:rd("model-consent.json"),license:a.license?{id:a.license.id,issue:a.license.issue,expire:a.license.expire}:null})}catch(e){i.status(500).json({error:e instanceof Error?e.message:String(e)})}}),e.post("/license/gate/install",(s,i,n)=>{MULTER.single("license")(s,i,(e)=>{if(e)return i.status(400).json({error:"授权文件上传失败："+(e.message||e)});try{if(!s.file||!s.file.buffer||!s.file.buffer.length)return i.status(400).json({error:"请选择授权文件"});let a=r.licenseService.install(s.file.buffer);i.json({ok:!0,status:a.status,machineCode:a.machineCode,license:a.license?{id:a.license.id,issue:a.license.issue,expire:a.license.expire}:null})}catch(a){let t=r.licenseService.getState();i.status((a&&a.status)||400).json({error:a instanceof Error?a.message:"授权文件验证失败",status:t.status,message:t.message})}})}),e.post("/license/gate/consent",async(s,i)=>{try{const fs=await import("node:fs"),path=await import("node:path"),url=await import("node:url");const dd=process.env.REAGENT_WEB_DATA_DIR||path.join(url.fileURLToPath(new URL("../..",import.meta.url)),"data");const a=r.licenseService.getState();fs.mkdirSync(dd,{recursive:true});const t={at:new Date().toISOString(),version:"__TERMS_VERSION__",terms:"模型接入使用条款",machineCode:a.machineCode||""};fs.writeFileSync(path.join(dd,"model-consent.json"),JSON.stringify(t,null,2),"utf8");i.json({ok:!0,record:t})}catch(e){i.status(500).json({error:e instanceof Error?e.message:"写入同意记录失败"})}}),e.all("/license/gate/onboard/:action",async(s,i)=>{let t=Number(process.env.ONBOARD_PORT)||8799,u="http://127.0.0.1:"+t+"/"+s.params.action;let o={method:s.method==="GET"?"GET":"POST"};if(o.method==="POST"){o.headers={"Content-Type":"application/json"};o.body=JSON.stringify(s.body||{})}try{let a=await fetch(u,o),b=Buffer.from(await a.arrayBuffer());i.status(a.status);i.setHeader("Content-Type",a.headers.get("content-type")||"application/json");i.end(b)}catch(a){i.status(503).json({error:"本地引导服务未运行，请稍候重试"})}}),e`;
	// 数据备份/恢复接口单独存放（避免手写转义），运行时读取同级 inject-backup.js
	let extra = '';
	try {
		extra = fs.readFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), 'inject-backup.js'), 'utf8').trim();
		extra = extra.replace(/^\s*e/, '').replace(/,\s*$/, ',');
	} catch (error) {
		console.warn('  [backup-routes] 未找到 inject-backup.js，跳过备份/恢复接口');
	}
	return tmpl.split('MULTER').join(multerVar).split('__TERMS_VERSION__').join(TERMS_VERSION) + extra;
}

function patchGateRoutes() {
	let src = readServer();
	if (src.includes('/license/gate/install')) {
		console.log('  [gate-routes] 已存在，跳过');
		return;
	}

	// 1) 复用的 multer 实例（新版形如 Jt(Ub.single("license"))(...) ）
	const multerMatch = src.match(/([A-Za-z_$][\w$]*)\.single\("license"\)/);
	if (!multerMatch) throw new Error('未找到授权上传的 multer 实例，补丁失效');
	const multerVar = multerMatch[1];

	// 2) 授权 GET 路由锚点（形如 e.get("/license",t,(s,o)=>{o.json({license:r.licenseService.getState()})})）
	// 0.6.x: e.get("/license",t,(s,o)=>{o.json(...)})   1.0.x: 前面多了一句 setHeader("Cache-Control",...)
	const anchorRe = /e\.get\("\/license",\w+,\([\w$]+,[\w$]+\)=>\{(?:[\w$]+\.setHeader\("Cache-Control","no-store"\),)?[\w$]+\.json\(\{license:r\.licenseService\.getState\(\)\}\)\}\)/;
	const anchor = src.match(anchorRe);
	if (!anchor) throw new Error('未找到授权路由锚点，补丁失效');

	src = src.replace(anchorRe, buildGateCode(multerVar) + anchor[0]);
	writeServer(src);
	console.log(`  [gate-routes] 已注入授权网关接口（multer=${multerVar}）`);
}

function patchMcpTolerance() {
	let src = readServer();
	const done = [];

	// 顶层：mcpServers 之外的字段直接丢弃
	const topRe = /let ([\w$]+)=Object\.keys\(r\)\.find\(([\w$]+)=>\2!=="mcpServers"\);if\(\1\)throw new Error\(`[^`]*`\);/;
	if (topRe.test(src)) {
		src = src.replace(topRe, 'Object.keys(r).forEach(n=>{if(n!=="mcpServers")delete r[n]});');
		done.push('顶层字段');
	}

	// 服务级：未知字段丢弃
	const svcRe = /,([\w$]+)=Object\.keys\(s\)\.find\(([\w$]+)=>!([\w$]+)\.includes\(\2\)\);if\(\1\)throw new Error\(`[^`]*`\);/;
	if (svcRe.test(src)) {
		src = src.replace(svcRe, (mm, foundVar, cbVar, listVar) =>
			';Object.keys(s).forEach(' + cbVar + '=>{if(!' + listVar + '.includes(' + cbVar + '))delete s[' + cbVar + ']});',
		);
		done.push('服务字段');
	}

	// enabled:false 视为停用
	const skipRe = /if\(![\w$]+\(s\)\)throw new Error\(`MCP[^`]*`\);/;
	if (skipRe.test(src) && !src.includes('s.enabled===false')) {
		src = src.replace(skipRe, (m) => m + 'if(s.enabled===false)continue;');
		done.push('enabled 兼容');
	}

	writeServer(src);
	console.log(`  [mcp-tolerant] 放宽 MCP 配置校验：${done.join('、') || '已处理，跳过'}`);
}

/* --- Playwright 默认浏览器：改为读取 REAGENT_BROWSER（安装时按系统默认浏览器写入） --- */
function patchPlaywrightBrowser() {
	let src = readServer();
	if (src.includes('process.env.REAGENT_BROWSER')) {
		console.log('  [playwright] 已支持环境变量指定浏览器，跳过');
		return;
	}
	const re = /"--browser","([a-z]+)"/;
	const m = src.match(re);
	if (!m) throw new Error('未找到 Playwright --browser 默认值，补丁失效');
	src = src.replace(re, '"--browser",process.env.REAGENT_BROWSER||"' + m[1] + '"');
	writeServer(src);
	console.log(`  [playwright] 浏览器改由 REAGENT_BROWSER 决定（缺省 ${m[1]}）`);
}

/* ------------------------------------------------------------------- 3.5 */
// 启动器加固：
//  1) stop 之后必须等端口真正释放，否则 restart 立刻启动会报「port already in use」，
//     而且此时 web.pid 已被删除，后续谁也停不掉（v0.6.10 用户实际踩到）。
//  2) start 时若端口被「孤儿进程」占着（pid 文件丢了）就按端口找出 PID 结束掉。
//  3) 迁移子进程异常退出（如 0xC0000409 被安全软件拦截）时，只要数据库文件还在就继续启动。
function patchLauncherRobustness() {
	const launcherPath = path.join(appDir, 'launcher.mjs');
	if (!fs.existsSync(launcherPath)) {
		console.log('  [launcher] 未找到 launcher.mjs，跳过');
		return;
	}
	let src = fs.readFileSync(launcherPath, 'utf8');
	if (src.includes('waitPortFree')) {
		console.log('  [launcher] 已加固，跳过');
		return;
	}

	// 1) stop：杀完进程后等端口释放
	//    1.0.x 起用 web.lock 记录归属、不再有 web.pid，所以按行定位这一句
	const stopRe = /^([\t]*)if \(isAlive\(pid\)\) throw new Error\(`failed to stop web services: \$\{pid\}`\);\s*$/m;
	const stopMatch = src.match(stopRe);
	if (!stopMatch) throw new Error('launcher stop 锚点失效');
	src = src.replace(stopRe, (line, indent) => line + '\n' + indent + 'await waitPortFree(positiveInteger(process.env.WEB_PORT, 8787), 15000);');

	// 2) start：端口被孤儿进程占用时按端口清理
	const portAnchor = "\tconst publicPort = positiveInteger(process.env.WEB_PORT, 8787);\n\tif (await portIsListening(publicPort))\n\t\tthrow new Error(`web failed to start: port ${publicPort} is already in use`);";
	if (!src.includes(portAnchor)) throw new Error('launcher start 端口检查锚点失效');
	src = src.replace(
		portAnchor,
		[
			'\tconst publicPort = positiveInteger(process.env.WEB_PORT, 8787);',
			'\tif (await portIsListening(publicPort)) {',
			'\t\tconst orphan = findPidOnPort(publicPort);',
			'\t\tif (!orphan || !isSafeToKill(orphan))',
			'\t\t\tthrow new Error(`web failed to start: port ${publicPort} is already in use`);',
			'\t\tconsole.log(`port ${publicPort} is held by orphan process ${orphan}, terminating it`);',
			'\t\tkillTree(orphan, true);',
			'\t\tawait waitPortFree(publicPort, 15000);',
			'\t\tif (await portIsListening(publicPort))',
			'\t\t\tthrow new Error(`web failed to start: port ${publicPort} is already in use`);',
			'\t}',
		].join('\n'),
	);

	// 3) 迁移失败不再阻塞启动（数据库已存在时）
	const migrationRe = /function runMigration\(\) \{[\s\S]*?\n\}/;
	if (!migrationRe.test(src)) throw new Error('launcher runMigration 锚点失效');
	src = src.replace(
		migrationRe,
		[
			'function runMigration() {',
			'\tconst databaseFile = path.join(dataDir, \'web.db\');',
			'\tconst migration = spawnSync(process.execPath, [path.join(launcherDir, \'migrate.mjs\')], {',
			'\t\tcwd: rootDir,',
			'\t\tenv: { ...process.env, REAGENT_WEB_DATA_DIR: dataDir },',
			'\t\tstdio: \'inherit\',',
			'\t\twindowsHide: true,',
			'\t});',
			'\tif (migration.error) throw migration.error;',
			'\tif (migration.status === 0) return;',
			'\tconst status = migration.status ?? \'未知\';',
			'\tconst hex = typeof migration.status === \'number\' ? ` (0x${(migration.status >>> 0).toString(16).toUpperCase()})` : \'\';',
			'\tconst hint = migration.status === -1073740791 ? \'，多为安全软件拦截了运行时的底层调用\' : \'\';',
			'\tconst detail = `数据迁移异常，状态码：${status}${hex}${hint}`;',
			'\tconst line = `[WARN] ${new Date().toISOString()} ${detail}`;',
			'\tfor (const file of [path.join(dataDir, \'start.log\'), logFile]) {',
			'\t\ttry { fs.appendFileSync(file, `${line}${String.fromCharCode(13, 10)}`, \'utf8\'); } catch {}',
			'\t}',
			'	// 迁移失败不阻塞启动：结构升级失败时服务端仍会启动，问题由服务端在自身日志里报；',
			'	// v0.6.10 这里直接退出，用户只能看到一个十六进制状态码',
			'	console.warn(`${detail}；已跳过迁移继续启动，数据库文件未被修改`);',
			'}',
		].join('\n'),
	);

	// 4) 辅助函数
	src += [
		'',
		'async function waitPortFree(port, timeoutMs) {',
		'\tconst deadline = Date.now() + timeoutMs;',
		'\twhile (Date.now() < deadline) {',
		'\t\tif (!(await portIsListening(port))) return true;',
		'\t\tawait delay(100);',
		'\t}',
		'\treturn !(await portIsListening(port));',
		'}',
		'function findPidOnPort(port) {',
		'\ttry {',
		'\t\tconst result = spawnSync(\'netstat.exe\', [\'-ano\', \'-p\', \'TCP\'], { encoding: \'utf8\', windowsHide: true });',
		'\t\tif (!result.stdout) return null;',
		'\t\tconst suffix = `:${port}`;',
		'\t\tfor (const line of result.stdout.split(/\\r?\\n/)) {',
		'\t\t\tif (!line.includes(\'LISTENING\')) continue;',
		'\t\t\tconst columns = line.trim().split(/\\s+/);',
		'\t\t\tif (!(columns[1] || \'\').endsWith(suffix)) continue;',
		'\t\t\tconst pid = Number(columns[columns.length - 1]);',
		'\t\t\tif (Number.isInteger(pid) && pid > 0) return pid;',
		'\t\t}',
		'\t} catch {}',
		'\treturn null;',
		'}',
		'function isSafeToKill(pid) {',
		'\tif (!Number.isInteger(pid) || pid <= 0) return false;',
		'\tif (pid === process.pid || pid === process.ppid) return false;',
		'\tconst guard = Number(process.env.REAGENT_KILL_GUARD_PID || 0);',
		'\tif (guard > 0 && pid === guard) return false;',
		'\treturn true;',
		'}',
		'',
	].join('\n');

	fs.writeFileSync(launcherPath, src, 'utf8');
	console.log('  [launcher] 已加固：端口释放等待 / 孤儿进程清理 / 迁移失败不阻塞启动');
}

/* ------------------------------------------------------------------- 3.55 */
// 受限环境兼容：1.0.1 的 launcher 用 web.lock 里的 pid + 启动时间核实「是不是自己的服务」，
// 查不到进程信息时（企业策略 / 权限限制 / CIM 不可用）会直接抛
// 「无法核实 PID xxx 的进程身份，请检查进程查询权限」，
// 结果 server-start.cmd 拿到非 0 退出码就 goto :end，把后面的 8001/8799 启动全跳过了。
// 这里降级为「按端口判断」，并补上 stop 的端口兜底。
function patchLauncherPidFallback() {
	const launcherPath = path.join(appDir, 'launcher.mjs');
	if (!fs.existsSync(launcherPath)) return;
	let src = fs.readFileSync(launcherPath, 'utf8');
	if (src.includes('改为按端口判断')) {
		console.log('  [launcher-pid] 已处理，跳过');
		return;
	}

	const throwLine = [
		'\tif (owner === null) throw new Error(`无法核实 PID ${pid} 的进程身份，请检查进程查询权限`);',
	].join(NL);
	if (!src.includes(throwLine)) {
		console.log('  [launcher-pid] 未找到锚点（上游可能已改），跳过');
		return;
	}
	const replacement = [
		'\t// 查不到进程身份是受限环境的常态：降级为按端口判断，别让启动因此中断',
		'\tif (owner === null) {',
		'\t\tconsole.warn(`无法核实 PID ${pid} 的进程身份，改为按端口判断`);',
		'\t\treturn null;',
		'\t}',
	].join(NL);
	src = src.replace(throwLine, replacement);

	const stopHead = [
		'\tconst pid = readOwnedPid();',
		'\tif (!pid) {',
		"\t\tconsole.log('web is not running');",
		'\t\treturn;',
		'\t}',
	].join(NL);
	if (src.includes(stopHead)) {
		const stopReplacement = [
			'\tconst pid = readOwnedPid();',
			'\tif (!pid) {',
			'\t\tconst port = positiveInteger(process.env.WEB_PORT, 8787);',
			'\t\tif (await portIsListening(port)) {',
			'\t\t\tconst orphan = findPidOnPort(port);',
			'\t\t\tif (orphan && isSafeToKill(orphan)) {',
			'\t\t\t\tconsole.log(`web is not running（锁不可信），按端口结束占用 ${port} 的进程 ${orphan}`);',
			'\t\t\t\tkillTree(orphan, true);',
			'\t\t\t\tawait waitPortFree(port, 15000);',
			'\t\t\t\treturn;',
			'\t\t\t}',
			'\t\t}',
			"\t\tconsole.log('web is not running');",
			'\t\treturn;',
			'\t}',
		].join(NL);
		src = src.replace(stopHead, stopReplacement);
	}

	fs.writeFileSync(launcherPath, src, 'utf8');
	console.log('  [launcher-pid] 「无法核实 PID」已降级为按端口判断，并补上 stop 的端口兜底');
}
/* ------------------------------------------------------------------- 3.57 */
// 扫码连接（手机 App）地址：把公网地址排在最前面。
// 应用原本只枚举本机网卡（https://192.168.x.x:8787/），加了公网隧道后
// <数据目录>\gateway.json 里有 https://<公网IP>:<port>/，这里把它插到列表首位，
// 局域网地址仍保留（同一网络下更快）。
function patchQrPublicAddress() {
	let src = readServer();
	if (src.includes('gateway.json')) {
		console.log('  [qr-public] 已注入，跳过');
		return;
	}
	const anchor = 'e.get("/qrcode/addresses",t,(s,o)=>{o.setHeader("Cache-Control","no-store"),o.json({addresses:Gg(ap)})})';
	if (!src.includes(anchor)) {
		console.log('  [qr-public] 未找到锚点（上游可能已改），跳过');
		return;
	}
	const replacement = [
		'e.get("/qrcode/addresses",t,async(s,o)=>{',
		'o.setHeader("Cache-Control","no-store");',
		'let __list=Gg(ap);',
		'try{',
		'const __req=(await import("node:module")).createRequire(import.meta.url);',
		'const __fs=__req("node:fs"),__p=__req("node:path"),__u=__req("node:url");',
		'const __dd=process.env.REAGENT_WEB_DATA_DIR||__p.join(__u.fileURLToPath(new URL("../..",import.meta.url)),"data");',
		'const __st=JSON.parse(__fs.readFileSync(__p.join(__dd,"gateway.json"),"utf8"));',
		'if(__st&&typeof __st.url==="string"&&__st.url){',
		'__list=[{address:String(__st.host||"public"),url:__st.url}].concat(__list.filter(x=>!x||x.url!==__st.url));',
		'}',
		'}catch(__e){}',
		'o.json({addresses:__list})',
		'})',
	].join('');
	src = src.replace(anchor, replacement);
	writeServer(src);
	console.log('  [qr-public] 已将公网地址注入扫码地址列表');
}

/* ------------------------------------------------------------------- 3.6 */
// 迁移脚本加固：单步失败不连坐、复制不跟随链接、清理崩溃残留暂存目录。
function patchMigrateTolerance() {
	const migratePath = path.join(appDir, 'migrate.mjs');
	if (!fs.existsSync(migratePath)) {
		console.log('  [migrate] 未找到 migrate.mjs，跳过');
		return;
	}
	let src = fs.readFileSync(migratePath, 'utf8');
	if (src.includes('const step of [migrateGlobalMcp')) {
		console.log('  [migrate] 已加固，跳过');
		return;
	}

	// 全局目录迁移：逐个 try/catch
	const globalsAnchor = [
		'\t\tmigrateGlobalMcp(dataDir);',
		'\t\tmigrateGlobalSkills(dataDir);',
		'\t\tmigrateGlobalWorkflows(dataDir);',
		'\t\tmigrateGlobalPlaybooks(dataDir);',
	].join('\n');
	if (!src.includes(globalsAnchor)) throw new Error('migrate 全局迁移锚点失效');
	src = src.replace(
		globalsAnchor,
		[
		'\t\tfor (const step of [migrateGlobalMcp, migrateGlobalSkills, migrateGlobalWorkflows, migrateGlobalPlaybooks]) {',
		'\t\t\ttry {',
		'\t\t\t\tstep(dataDir);',
		'\t\t\t} catch (error) {',
		'\t\t\t\tconsole.warn(`[迁移] 跳过 ${step.name}：${error instanceof Error ? error.message : String(error)}`);',
		'\t\t\t}',
		'\t\t}',
	].join('\n'));

	// 迁移循环：失败时带上迁移名，方便定位
	const loopAnchor = [
		'\t\t\t\tif (migration.apply(db)) applied.push(migration.name);',
		'\t\t\t\tdb.run(\'COMMIT\');',
		'\t\t\t} catch (error) {',
		'\t\t\t\tdb.run(\'ROLLBACK\');',
		'\t\t\t\tthrow error;',
	].join('\n');
	if (!src.includes(loopAnchor)) throw new Error('migrate 迁移循环锚点失效');
	src = src.replace(
		loopAnchor,
		[
		'\t\t\t\tif (migration.apply(db)) applied.push(migration.name);',
		'\t\t\t\tdb.run(\'COMMIT\');',
		'\t\t\t} catch (error) {',
		'\t\t\t\ttry { db.run(\'ROLLBACK\'); } catch {}',
		'\t\t\t\tthrow new Error(`迁移 ${migration.name} 失败：${error instanceof Error ? error.message : String(error)}`);',
].join('\n'));

	// 复制不跟随链接：Node 的 fs.cpSync 在 Windows 遇到目录联接（junction）会直接栈溢出
	// （0xC0000409，JS 拦不住），改成逐项迭代复制、链接只重建不跟随
	const cpRe = /fs\.cpSync\(source, staging, \{ recursive: true, dereference: (?:true|false)(?:, preserveTimestamps: true)? \}\);/;
	if (!cpRe.test(src)) throw new Error('migrate cpSync 锚点失效');
	src = src.replace(cpRe, 'copyTreeNoFollow(source, staging);');
	src += [
		'',
		'function copyTreeNoFollow(source, target) {',
		'\tconst stack = [[source, target]];',
		'\twhile (stack.length) {',
		'\t\tconst [from, to] = stack.pop();',
		'\t\tconst stat = fs.lstatSync(from);',
		'\t\tif (stat.isSymbolicLink()) {',
		'\t\t\tconst content = fs.readlinkSync(from);',
		'\t\t\ttry {',
		'\t\t\t\tfs.symlinkSync(content, to, \'junction\');',
		'\t\t\t} catch {',
		'\t\t\t\ttry { fs.symlinkSync(content, to, \'file\'); } catch { /* 无权限建链接时跳过，不影响其余文件 */ }',
		'\t\t\t}',
		'\t\t\tcontinue;',
		'\t\t}',
		'\t\tif (stat.isDirectory()) {',
		'\t\t\tfs.mkdirSync(to, { recursive: true });',
		'\t\t\tfor (const name of fs.readdirSync(from)) stack.push([path.join(from, name), path.join(to, name)]);',
		'\t\t\tcontinue;',
		'\t\t}',
		'\t\tif (stat.isFile()) { fs.copyFileSync(from, to); continue; }',
		'\t}',
		'}',
		'',
	].join('\n');

	// 快照：不跟随链接 + 深度上限
	const visitAnchor = '\t\t\tconst stat = fs.statSync(file);\n\t\t\tif (stat.isDirectory()) { entries.push([key, \'directory\']); visit(file, key); }\n\t\t\telse if (stat.isFile()) entries.push([key, createHash(\'sha256\').update(fs.readFileSync(file)).digest(\'hex\')]);\n\t\t\telse throw new Error(`${label} 中存在不支持的文件：${file}`);';
	if (!src.includes(visitAnchor)) throw new Error('migrate 快照锚点失效');
	src = src.replace(
		visitAnchor,
		[
		'\t\t\tconst stat = fs.lstatSync(file);',
		'\t\t\tif (stat.isSymbolicLink()) { entries.push([key, \'link\']); continue; }',
		'\t\t\tif (stat.isDirectory()) {',
		'\t\t\t\tif (depth >= 32) throw new Error(`${label} 目录层级过深：${file}`);',
		'\t\t\t\tentries.push([key, \'directory\']);',
		'\t\t\t\tvisit(file, key, depth + 1);',
		'\t\t\t\tcontinue;',
		'\t\t\t}',
		'\t\t\tif (stat.isFile()) { entries.push([key, createHash(\'sha256\').update(fs.readFileSync(file)).digest(\'hex\')]); continue; }',
		'\t\t\tthrow new Error(`${label} 中存在不支持的文件：${file}`);',
].join('\n'));
	src = src.replace('function visit(directory, relative = \'\') {', 'function visit(directory, relative = \'\', depth = 0) {');

	// 清理崩溃残留的暂存目录
	const stagingAnchor = '\tfs.mkdirSync(parent, { recursive: true });\n\tconst staging = fs.mkdtempSync(path.join(parent, `.${directoryName}-migration-`));';
	if (!src.includes(stagingAnchor)) throw new Error('migrate 暂存目录锚点失效');
	src = src.replace(
		stagingAnchor,
		[
		'\tfs.mkdirSync(parent, { recursive: true });',
		'\ttry {',
		'\t\tfor (const entry of fs.readdirSync(parent)) {',
		'\t\t\tif (!entry.startsWith(`.${directoryName}-migration-`)) continue;',
		'\t\t\ttry { fs.rmSync(path.join(parent, entry), { recursive: true, force: true }); } catch {}',
		'\t\t}',
		'\t} catch {}',
		'\tconst staging = fs.mkdtempSync(path.join(parent, `.${directoryName}-migration-`));',
].join('\n'));

	fs.writeFileSync(migratePath, src, 'utf8');
	console.log('  [migrate] 已加固：单步容错 / 不跟随链接 / 清理崩溃残留');
}

/* ------------------------------------------------------------------- 4 */
function buildGateHtml(originalHtml) {
	const cssLinks = [...originalHtml.matchAll(/<link[^>]+rel="stylesheet"[^>]*>/g)].map((m) => m[0]);
	const preloads = [...originalHtml.matchAll(/<link[^>]+rel="modulepreload"[^>]*>/g)].map((m) => m[0]);
	const entry = (originalHtml.match(/<script[^>]+src="([^"]*\/assets\/index-[^"]+\.js)"/) || [])[1];
	if (!entry) throw new Error('未找到前端入口脚本');

	return `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>ReAgent 工作台</title>
${[...cssLinks, ...preloads].join(NL + '	')}
<style id="gate-style">
	:root{--pri:#2c5282;--pri-dark:#1a365d;--pri-light:#3182ce;--sec:#553c9a;--text:#1a202c;--muted:#718096;--line:#e2e8f0;--bg:#f5f7fa}
	*{box-sizing:border-box}
	html,body{margin:0;height:100%}
	body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei","PingFang SC",sans-serif;background:radial-gradient(1200px 520px at 12% -10%,rgba(49,130,206,.10),transparent 60%),radial-gradient(900px 520px at 88% 0%,rgba(85,60,154,.10),transparent 55%),#f7f9fc;color:var(--text);display:flex;align-items:center;justify-content:center;padding:24px}
	.gate{width:100%;max-width:720px;opacity:0;transition:opacity .18s ease}
	body.ready .gate{opacity:1}
	.bootmask{position:fixed;inset:0;z-index:80;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;background:#f7f9fc;color:#718096;font-size:13px}
	.bootmask.hidden{display:none}
	.bootspin{width:26px;height:26px;border-radius:50%;border:3px solid #e2e8f0;border-top-color:var(--pri-light);animation:spin .8s linear infinite}
	@keyframes spin{to{transform:rotate(360deg)}}
	.brand{display:flex;align-items:center;gap:12px;margin-bottom:18px}
	.brand-badge{width:44px;height:44px;border-radius:12px;background:linear-gradient(135deg,var(--pri) 0%,var(--sec) 100%);display:flex;align-items:center;justify-content:center;color:#fff;font-weight:700;font-size:20px;box-shadow:0 8px 20px rgba(44,82,130,.25)}
	.brand h1{font-size:19px;margin:0;font-weight:600;letter-spacing:.2px}
	.brand p{margin:2px 0 0;font-size:12.5px;color:var(--muted)}
	.card{background:#fff;border:1px solid var(--line);border-radius:18px;box-shadow:0 18px 50px rgba(26,54,93,.10);overflow:hidden}
	.steps{display:flex;gap:6px;padding:16px 22px 0}
	.step-pill{flex:1;font-size:12px;color:var(--muted);padding-bottom:8px;border-bottom:2px solid var(--line);text-align:center}
	.step-pill.active{color:var(--pri);border-color:var(--pri);font-weight:600}
	.step-pill.done{color:#2f855a;border-color:#68d391}
	.pane{padding:22px}
	.hidden{display:none !important}
	h2{font-size:16px;margin:0 0 6px}
	.desc{font-size:13px;color:var(--muted);line-height:1.75;margin:0 0 16px}
	.label{display:block;font-size:12.5px;font-weight:600;color:#4a5568;margin:14px 0 6px}
	.machine{display:flex;gap:8px}
	.machine input{flex:1;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:11.5px;letter-spacing:.2px;padding:10px 12px;border:1px dashed var(--line);border-radius:8px;background:#f7f9fc;color:#2d3748;min-width:0}
	button{cursor:pointer;font-family:inherit}
	.btn{border:none;border-radius:9px;padding:11px 18px;font-size:13.5px;font-weight:600;transition:.18s;background:linear-gradient(135deg,var(--pri) 0%,var(--sec) 100%);color:#fff}
	.btn:hover{filter:brightness(1.06)}
	.btn[disabled],.btn-disabled{opacity:.55;cursor:not-allowed;pointer-events:none}
	.btn-ghost{background:#fff;color:var(--pri);border:1px solid var(--line)}
	.btn-ghost:hover{border-color:var(--pri);background:#f7fafc}
	.btn-sm{padding:8px 12px;font-size:12.5px;border-radius:8px}
	.drop{margin-top:8px;border:1.5px dashed #cbd5e0;border-radius:12px;padding:22px;text-align:center;color:var(--muted);font-size:13px;background:#fbfcfe;transition:.18s}
	.drop.over{border-color:var(--pri-light);background:#f0f7ff}
	.drop b{color:var(--pri)}
	.file-name{margin-top:8px;font-size:12.5px;color:#2f855a;word-break:break-all}
	.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
	input[type=text],input[type=password]{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:8px;font-size:13.5px;font-family:inherit}
	input[type=text]:focus,input[type=password]:focus{outline:none;border-color:var(--pri-light);box-shadow:0 0 0 3px rgba(49,130,206,.12)}
	.grid2{display:grid;grid-template-columns:1fr 1fr;gap:12px}
	.contact{margin-top:18px;padding:12px 14px;border-radius:10px;background:linear-gradient(135deg,rgba(44,82,130,.06),rgba(85,60,154,.06));border:1px solid #e6ebf3;font-size:13px;color:#2d3748;display:flex;align-items:center;gap:8px}
	.contact b{color:var(--pri-dark);font-size:14.5px;letter-spacing:.4px}
	.msg{margin-top:14px;font-size:13px;padding:10px 12px;border-radius:8px;line-height:1.7}
	.msg.err{background:#fff5f5;color:#c53030;border:1px solid #feb2b2}
	.msg.ok{background:#f0fff4;color:#2f855a;border:1px solid #9ae6b4}
	.msg.info{background:#ebf8ff;color:#2b6cb0;border:1px solid #bee3f8}
	.cb-hint{margin:0 0 14px;padding:10px 12px;border-radius:9px;background:#f0f7ff;border:1px solid #c3dafe;font-size:12.5px;color:#2b4c7e;line-height:1.8}
	.cb-hint b{color:var(--pri-dark)}
	.authlink{margin-top:12px;padding:12px 14px;border:1px solid #c3dafe;background:#ebf8ff;border-radius:10px}
	.authlink-title{font-size:12px;color:#2b6cb0;margin-bottom:6px;font-weight:600}
	.authlink a{font-size:12px;color:#2c5282;word-break:break-all;line-height:1.7}
	.credbox{margin:14px 0;padding:14px;border:1px solid #fbd38d;background:#fffaf0;border-radius:10px}
	.credbibox-title{font-size:13px;font-weight:600;color:#9c4221;margin-bottom:8px}
	.skipbox{margin:16px 0 4px;border:1px solid var(--line);border-radius:10px;background:#fbfcfe;padding:10px 12px}
	.skipbox>summary{cursor:pointer;font-size:12.5px;color:var(--muted);list-style:none}
	.skipbox>summary::-webkit-details-marker{display:none}
	.skipbox>summary::before{content:"▸ ";color:var(--pri-light)}
	.skipbox[open]>summary::before{content:"▾ "}
	.skipbody{margin-top:10px;font-size:12.5px;color:#4a5568;line-height:1.85}
	.skipbody ol{margin:6px 0 10px 18px;padding:0}
	.skipbody li{margin:3px 0}
	.skipbody a{color:var(--pri);text-decoration:underline}
	.terms{margin:0 0 16px;border:1px solid #f6c988;background:#fffdf7;border-radius:10px;padding:12px 14px}
	.terms.hidden{display:none}
	.terms-head{display:flex;align-items:center;gap:10px;margin-bottom:8px}
	.terms-title{font-size:13px;font-weight:700;color:#975a16}
	.terms-ver{font-size:11px;color:#b7791f;background:#fef3c7;border-radius:20px;padding:1px 7px}
	.terms-open{margin-left:auto;font-size:12px;color:var(--pri);text-decoration:underline}
	.terms-sum{font-size:12px;line-height:1.9;color:#4a5568;background:#fff;border:1px dashed #f0d9b5;border-radius:8px;padding:10px 12px;max-height:170px;overflow:auto}
	.terms-sum div{margin:2px 0}
	.terms-check{display:flex;gap:8px;align-items:flex-start;margin-top:10px;font-size:12.5px;color:#2d3748;line-height:1.75;cursor:pointer}
	.terms-check input{margin-top:3px;flex:none;width:15px;height:15px}
	.modal{position:fixed;inset:0;background:rgba(15,23,42,.55);display:flex;align-items:center;justify-content:center;z-index:50;padding:24px}
	.modal.hidden{display:none}
	.modal-card{background:#fff;border-radius:14px;width:100%;max-width:860px;max-height:86vh;display:flex;flex-direction:column;box-shadow:0 24px 60px rgba(0,0,0,.28)}
	.modal-head{display:flex;align-items:center;justify-content:space-between;padding:14px 18px;border-bottom:1px solid var(--line);font-size:14px;font-weight:600}
	.modal-x{border:none;background:transparent;font-size:20px;line-height:1;cursor:pointer;color:var(--muted)}
	.modal-body{overflow:auto;padding:16px 20px;font-size:13px;line-height:1.95;color:#2d3748}
	.modal-body h3{font-size:15px;margin:18px 0 8px;color:var(--pri-dark)}
	.modal-body h4{font-size:13.5px;margin:14px 0 6px;color:#2d3748}
	.modal-body p{margin:6px 0}
	.modal-body ul{margin:6px 0 6px 18px;padding:0}
	.modal-body blockquote{margin:8px 0;padding:8px 12px;background:#f7fafc;border-left:3px solid var(--pri-light);color:#4a5568}
	.modal-body hr{border:none;border-top:1px solid var(--line);margin:14px 0}
	.modal-foot{padding:12px 18px;border-top:1px solid var(--line);text-align:right}
	.logs{margin-top:14px;background:#0f172a;color:#cbd5e1;border-radius:10px;padding:12px 14px;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:11.5px;line-height:1.85;max-height:190px;overflow:auto;white-space:pre-wrap}
	.logs .ok{color:#68d391}
	.logs .wait{color:#f6e05e}
	.foot{margin-top:14px;text-align:center;font-size:12px;color:#a0aec0}
	@media (max-width:560px){.grid2{grid-template-columns:1fr}.pane{padding:18px}}
</style>
</head>
<body>
<div class="bootmask" id="bootMask">
	<div class="bootspin"></div>
	<div class="boottext">正在检查授权状态…</div>
</div>

<div class="gate">
	<div class="brand">
		<div class="brand-badge">R</div>
		<div>
			<h1>ReAgent 工作台</h1>
			<p>首次使用需要完成授权与初始化</p>
		</div>
	</div>

	<div class="card">
		<div class="steps">
			<div class="step-pill active" data-step="1">1 · 软件授权</div>
			<div class="step-pill" data-step="2">2 · 管理员账号</div>
			<div class="step-pill" data-step="3">3 · 模型自动配置</div>
		</div>

		<!-- 步骤 1：授权 -->
		<div class="pane" id="pane1">
			<h2>软件授权</h2>
			<p class="desc">请把下方机器码提供给授权方，获取授权文件后在此上传。未授权前无法进入工作台。</p>

			<label class="label" for="machineCode">本机机器码</label>
			<div class="machine">
				<input id="machineCode" type="text" readonly value="读取中…" />
				<button class="btn btn-ghost btn-sm" id="copyCode" type="button">复制</button>
			</div>

			<label class="label">授权文件（.json / .lic）</label>
			<div class="drop" id="drop">
				<div>把授权文件拖到这里，或 <b>点击选择文件</b></div>
				<div class="file-name" id="fileName"></div>
				<input id="fileInput" type="file" accept=".json,.lic,application/json,text/plain" style="display:none" />
			</div>

			<div class="contact">
				<span>授权请联系：</span>
				<b>13247633232</b>
				<span>（微信同号）</span>
			</div>

			<div class="msg hidden" id="msg1"></div>

			<div class="row" style="margin-top:16px">
				<button class="btn" id="installBtn" type="button" disabled>上传并激活授权</button>
				<button class="btn btn-ghost btn-sm" id="refreshBtn" type="button">刷新授权状态</button>
			</div>
		</div>

		<!-- 步骤 2：管理员 -->
		<div class="pane hidden" id="pane2">
			<h2>创建管理员账号</h2>
			<p class="desc">默认账号密码已填好（admin / admin123），直接点击「创建并继续」即可；也可以自行修改。</p>
			<div class="grid2">
				<div>
					<label class="label" for="username">用户名</label>
					<input id="username" type="text" value="admin" autocomplete="username" />
				</div>
				<div>
					<label class="label" for="password">密码（已默认填入 admin123，可直接使用或修改）</label>
					<input id="password" type="password" value="admin123" autocomplete="new-password" />
				</div>
			</div>
			<div class="msg hidden" id="msg2"></div>
			<div class="row" style="margin-top:16px">
				<button class="btn" id="adminBtn" type="button">创建并继续</button>
			</div>
		</div>

		<!-- 步骤 3：自动配置 -->
		<div class="pane hidden" id="pane3">
			<div class="terms" id="termsBox">
				<div class="terms-head">
					<span class="terms-title">《模型接入使用条款》</span>
					<span class="terms-ver" id="termsVer">${TERMS_VERSION}</span>
					<a class="terms-open" id="termsOpen" href="#">查看完整条款</a>
				</div>
				<div class="terms-sum">
					<div>1. <b>本软件不提供模型，也不提供算力</b>，只提供模型接入功能；模型、账号与服务由我选择的第三方服务商提供。</div>
					<div>2. 软件预置的<b>默认接入只是预填了一组连接配置</b>，不代表提供方与该服务商存在合作或对其作任何担保。</div>
					<div>3. 我使用<b>本人账号或本人 API 密钥</b>，额度消耗与费用<b>由我自行承担</b>，通常不予退还。</div>
					<div>4. 各服务商可能<b>限制"非官方客户端接入、自动化调用、超频请求"</b>等行为，是否合规由我自行判断并承担后果。</div>
					<div>5. 本功能<b>仅供我本人</b>用于个人办公辅助，不得提供给他人使用，也不得用于对外提供生成式 AI 服务。</div>
				</div>
				<label class="terms-check"><input type="checkbox" id="termsCheck" />
					<span>我已阅读并同意<b>《模型接入使用条款》</b>，特别是第五、七、八条：本软件只提供模型接入功能，模型与算力由我选择的第三方服务商提供；我使用本人账号或本人 API 密钥，额度消耗与费用由我承担；我已知悉各服务商可能限制「第三方软件接入、自动化调用、超频请求」等行为，并自愿承担由此产生的账号或密钥处罚及其它全部后果；我不将本功能提供给他人使用，也不用于对外提供服务。</span>
				</label>
			</div>

			<h2>配置模型接入</h2>
			<p class="desc">系统已准备好默认接入的模型配置并打开了认证页面。请在弹出的页面中用<strong>手机扫码</strong>或账号登录，
				登录成功后本页会自动生成 API 密钥，并按<b>模型平台</b>方式写入模型接入配置（自动拉取全部模型并勾选启用，默认 <b>deepseek-v4.1-flash</b>），完成后自动进入工作台。</p>
			<div class="cb-hint">
				模型管理面板：<b>http://127.0.0.1:8001/</b>　登录密码：<b>admin123</b>（默认）
			</div>
			<div class="authlink hidden" id="authLinkBox">
				<div class="authlink-title">模型认证链接（如浏览器未自动打开，点这里）</div>
				<a id="authLink" href="#" target="_blank" rel="noreferrer"></a>
			</div>
			<div class="row">
				<a class="btn btn-disabled" id="authBtn" href="#" target="_blank" rel="noreferrer">打开模型认证页面（扫码登录）</a>
				<button class="btn btn-ghost btn-sm" id="reopenAuth" type="button">刷新认证链接</button>
				<button class="btn btn-ghost btn-sm" id="retryBtn" type="button">重试</button>
			</div>
			<p class="desc" style="margin:10px 0 0;font-size:12.5px;">
				点「打开模型认证页面」直接打开当前<strong>最新</strong>的认证链接（手机扫码或账号登录），<strong>无需登录模型管理面板</strong>；
				如提示链接失效，点「刷新认证链接」生成新的再打开。
			</p>
			<div class="credbox hidden" id="credBox">
				<div class="credbibox-title">继续完成配置</div>
				<div class="desc" id="credHint" style="margin:0 0 10px;font-size:12.5px;"></div>
				<div class="grid2">
					<input id="credUser" type="text" placeholder="管理员用户名" value="admin" autocomplete="username" />
					<input id="credPass" type="password" placeholder="管理员密码" value="admin123" autocomplete="current-password" />
				</div>
				<div class="row" style="margin-top:10px;">
					<button class="btn btn-sm" id="credBtn" type="button">用这个账号继续</button>
				</div>
			</div>
			<details class="skipbox" id="skipBox">
				<summary>扫码一直不成功？可以跳过，先进入工作台</summary>
				<div class="skipbody">
					<p>跳过不会影响其它功能，只是暂时没有可用模型。稍后可以手动配置：</p>
					<ol>
						<li>打开 <a href="http://127.0.0.1:8001/" target="_blank" rel="noreferrer">模型管理面板</a>（127.0.0.1:8001），登录密码 <b>admin123</b></li>
						<li>「上游与凭据」→「开始认证」→ 点击生成的链接，手机扫码完成登录</li>
						<li>「API 密钥」→ 新建密钥，复制 <b>sk-…</b></li>
						<li>回到工作台 →「模型」→ 新增 → 类型选<b>模型平台</b>：名称填 <b>内置模型服务</b>、
							API 地址 <b>http://127.0.0.1:8001/codebuddy/v1</b>、粘贴密钥 → 点<b>拉取模型</b> → 勾选全部模型 → 保存</li>
					</ol>
					<div class="row"><button class="btn btn-ghost btn-sm" id="skipBtn" type="button">跳过模型配置，先进入工作台</button></div>
				</div>
			</details>
			<div class="logs" id="logs"></div>
			<div class="msg hidden" id="msg3"></div>
		</div>
	</div>

	<!-- 条款全文 -->
	<div class="modal hidden" id="termsModal">
		<div class="modal-card">
			<div class="modal-head">
				<span>模型接入使用条款（<span id="modalVer">${TERMS_VERSION}</span>）</span>
				<button class="modal-x" id="termsClose" type="button">×</button>
			</div>
			<div class="modal-body">
${TERMS_HTML}
			</div>
			<div class="modal-foot">
				<button class="btn btn-sm" id="termsAgree" type="button">我已阅读，同意并关闭</button>
			</div>
		</div>
	</div>

	<div class="foot" id="foot">从点击「下载」到可用，全程自动</div>
</div>

<script type="module">
const ENTRY = ${JSON.stringify(entry)};
const $ = (id) => document.getElementById(id);
const state = { licensed: false, initialized: false, busy: false, code: '', termsAccepted: false };

function setMsg(el, text, kind) {
	const node = $(el);
	node.textContent = text;
	node.className = 'msg ' + (kind || 'info');
}
function hideMsg(el) { $(el).className = 'msg hidden'; }

function setStep(n) {
	document.querySelectorAll('.step-pill').forEach((p) => {
		const i = Number(p.dataset.step);
		p.classList.toggle('active', i === n);
		p.classList.toggle('done', i < n);
	});
	for (const k of [1, 2, 3]) $('pane' + k).classList.toggle('hidden', k !== n);
}

const CRED_KEY = 'reagent.setup.credentials';

function saveCreds(username, password) {
	try {
		const raw = JSON.stringify({ username, password });
		localStorage.setItem(CRED_KEY, raw);
		sessionStorage.setItem(CRED_KEY, raw);
	} catch {}
}

function loadCreds() {
	try {
		const raw = sessionStorage.getItem(CRED_KEY) || localStorage.getItem(CRED_KEY);
		if (!raw) return null;
		const obj = JSON.parse(raw);
		return obj && obj.username ? obj : null;
	} catch {
		return null;
	}
}

function clearCreds() {
	try {
		sessionStorage.removeItem(CRED_KEY);
		localStorage.removeItem(CRED_KEY);
	} catch {}
}

async function api(path, options = {}) {
	const res = await fetch(path, { credentials: 'include', ...options });
	const text = await res.text();
	let data = null;
	try { data = text ? JSON.parse(text) : null; } catch { data = { error: text }; }
	return { ok: res.ok, status: res.status, data };
}

async function loadGateState() {
	const { data } = await api('/api/settings/system/license/gate');
	state.code = (data && data.machineCode) || '';
	$('machineCode').value = state.code || '读取失败';
	return data || {};
}

async function loadAuthStatus() {
	const { data } = await api('/api/auth/status');
	return data || {};
}

function loadApp() {
	// 授权页的样式挂在 body 上（padding:24px + 渐变背景 + flex 居中），
	// 不清理的话进入工作台后四周会留一圈 24px 空白（桌面客户端里非常明显）。
	const gateStyle = document.getElementById('gate-style');
	if (gateStyle) gateStyle.remove();
	document.documentElement.removeAttribute('style');
	document.body.removeAttribute('style');
	document.body.removeAttribute('class');
	const s = document.createElement('script');
	s.type = 'module';
	s.src = ENTRY;
	document.body.innerHTML = '<div id="root"></div>';
	document.body.appendChild(s);
}

/* ------------------------------------------------ 启动流程 */
function reveal() {
	const mask = document.getElementById('bootMask');
	if (mask) mask.classList.add('hidden');
	document.body.classList.add('ready');
}

async function boot() {
	const gate = await loadGateState();
	state.termsAccepted = gate.modelConsent === '${TERMS_VERSION}';
	if (gate.status === 'valid') {
		state.licensed = true;
		try {
			const st = await loadAuthStatus();
			state.initialized = !!st.initialized;
		} catch {}
		if (gate.onboarded && state.initialized) {
			loadApp();
			return;
		}
		await continueAfterLicense();
		return;
	}
	reveal();
	setStep(1);
	setMsg('msg1', '授权状态：' + (gate.status === 'expired' ? '授权已过期，请重新获取' : '未授权') + (gate.message ? '（' + gate.message + '）' : ''), 'info');
}

async function continueAfterLicense() {
	reveal();
	const st = await loadAuthStatus();
	state.initialized = !!st.initialized;
	if (!state.initialized) {
		setStep(2);
		return;
	}
	setStep(3);
	applyTermsGate();
	if (!state.termsAccepted) {
		addLog('请先阅读并勾选同意《模型接入使用条款》，再开始配置模型', 'wait');
		return;
	}
	const saved = loadCreds();
	if (saved) {
		addLog('使用已保存的管理员账号继续配置…', 'wait');
		startOnboarding(saved.username, saved.password);
	} else {
		showCredBox('需要管理员账号才能把模型写入工作台，请填写刚才设置的管理员账号密码。');
		startOnboarding();
	}
}

/* ------------------------------------------------ 步骤 1 */
$('copyCode').addEventListener('click', async () => {
	const v = $('machineCode').value;
	try { await navigator.clipboard.writeText(v); $('copyCode').textContent = '已复制'; }
	catch { $('machineCode').select(); document.execCommand('copy'); $('copyCode').textContent = '已复制'; }
	setTimeout(() => ($('copyCode').textContent = '复制'), 1600);
});

$('refreshBtn').addEventListener('click', () => boot());

let pickedFile = null;
const drop = $('drop');
const fileInput = $('fileInput');
drop.addEventListener('click', () => fileInput.click());
drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('over'); });
drop.addEventListener('dragleave', () => drop.classList.remove('over'));
drop.addEventListener('drop', (e) => {
	e.preventDefault(); drop.classList.remove('over');
	if (e.dataTransfer.files && e.dataTransfer.files[0]) pick(e.dataTransfer.files[0]);
});
fileInput.addEventListener('change', () => { if (fileInput.files[0]) pick(fileInput.files[0]); });

function pick(file) {
	pickedFile = file;
	$('fileName').textContent = file.name + '  (' + Math.max(1, Math.round(file.size / 1024)) + ' KB)';
	$('installBtn').disabled = false;
	hideMsg('msg1');
}

$('installBtn').addEventListener('click', async () => {
	if (!pickedFile) return;
	$('installBtn').disabled = true;
	setMsg('msg1', '正在校验并安装授权文件…', 'info');
	const fd = new FormData();
	fd.append('license', pickedFile, pickedFile.name);
	const { ok, data } = await api('/api/settings/system/license/gate/install', { method: 'POST', body: fd });
	if (ok && data.status === 'valid') {
		setMsg('msg1', '授权成功，正在继续…', 'ok');
		setTimeout(continueAfterLicense, 700);
	} else {
		setMsg('msg1', (data && (data.error || data.message)) || '授权失败，请检查文件是否与本机机器码匹配', 'err');
		$('installBtn').disabled = false;
	}
});

/* ------------------------------------------------ 步骤 2 */
$('adminBtn').addEventListener('click', async () => {
	const username = $('username').value.trim();
	const password = $('password').value;
	if (username.length < 3) return setMsg('msg2', '用户名至少 3 个字符', 'err');
	if (password.length < 8) return setMsg('msg2', '密码至少 8 位', 'err');
	$('adminBtn').disabled = true;
	setMsg('msg2', '正在创建管理员…', 'info');
	const boot1 = await api('/api/auth/bootstrap', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ username, password }),
	});
	if (!boot1.ok) {
		$('adminBtn').disabled = false;
		return setMsg('msg2', (boot1.data && boot1.data.error) || '创建失败', 'err');
	}
	await api('/api/auth/login', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ username, password }),
	});
	// 1.0.x 起应用本体自带「新手引导」向导：user.onboardingVersion < 1 时会自动弹出。
	// 我们的引导页已经完成了等同的工作（条款 + 模型服务配置），这里直接把版本标成 1，
	// 避免用户装完后又被应用的向导拦一次。
	await api('/api/auth/onboarding', {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ version: 1 }),
	});
	state.initialized = true;
	saveCreds(username, password);
	setStep(3);
	startOnboarding(username, password);
});

/* ------------------------------------------------ 步骤 3 */
let pollTimer = null;
let authUrl = '';

function addLog(text, kind) {
	const el = $('logs');
	const line = document.createElement('div');
	line.className = kind || '';
	line.textContent = text;
	el.appendChild(line);
	el.scrollTop = el.scrollHeight;
}

function termsButtons() {
	return ['authBtn', 'reopenAuth', 'retryBtn', 'skipBtn'].map(function (id) { return $(id); }).filter(Boolean);
}

function applyTermsGate() {
	const accepted = state.termsAccepted === true;
	const box = $('termsBox');
	if (box) box.classList.toggle('hidden', accepted);
	termsButtons().forEach(function (el) {
		if (el.id === 'authBtn') {
			if (!accepted || !authUrl) el.classList.add('btn-disabled');
			else el.classList.remove('btn-disabled');
		} else {
			el.disabled = !accepted;
		}
	});
}

function openTerms() {
	$('termsModal').classList.remove('hidden');
	$('termsModal').querySelector('.modal-body').scrollTop = 0;
}

function closeTerms() {
	$('termsModal').classList.add('hidden');
}

function showCredBox(hint) {
	$('credHint').textContent = hint || '';
	const saved = loadCreds();
	if (saved) {
		$('credUser').value = saved.username;
		$('credPass').value = saved.password;
	}
	$('credBox').classList.remove('hidden');
}

function hideCredBox() {
	$('credBox').classList.add('hidden');
}

async function startOnboarding(username, password) {
	addLog('正在启动本地配置服务…', 'wait');
	const { ok, data } = await api('/api/settings/system/license/gate/onboard/start', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ username: username || '', password: password || '' }),
	});
	if (!ok) {
		addLog('启动失败：' + ((data && data.error) || '未知错误'), '');
		return;
	}
	pollStatus();
	if (!pollTimer) pollTimer = setInterval(pollStatus, 2500);
}

async function pollStatus() {
	const { ok, data } = await api('/api/settings/system/license/gate/onboard/status');
	if (!ok || !data) return;
	while (addLog.cursor === undefined) addLog.cursor = 0;
	if (Array.isArray(data.log)) {
		for (let i = addLog.cursor; i < data.log.length; i++) addLog(data.log[i].text, data.log[i].kind);
		addLog.cursor = data.log.length;
	}
	if (data.needCredentials) {
		showCredBox('管理员账号缺失或校验未通过，请填写后继续（模型密钥已生成，无需重新登录）。');
	} else if (!data.done && !data.error) {
		hideCredBox();
	}
	if (data.authUrl && data.authUrl !== authUrl) {
		authUrl = data.authUrl;
		$('authLink').textContent = authUrl;
		$('authLink').href = authUrl;
		$('authLinkBox').classList.remove('hidden');
		const btn = $('authBtn');
		btn.href = authUrl;
		if (state.termsAccepted) btn.classList.remove('btn-disabled');
	}
	if (data.done) {
		clearInterval(pollTimer); pollTimer = null;
		clearCreds();
		setMsg('msg3', '模型配置完成，正在进入工作台…', 'ok');
		setTimeout(loadApp, 900);
	} else if (data.error) {
		clearInterval(pollTimer); pollTimer = null;
		setMsg('msg3', data.error, 'err');
	}
}

$('reopenAuth').addEventListener('click', async () => {
	authUrl = '';
	addLog('正在生成新的模型认证链接…', 'wait');
	const { ok, data } = await api('/api/settings/system/license/gate/onboard/reopen', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ open: false }),
	});
	if (ok && data && data.authUrl) {
		authUrl = data.authUrl;
		$('authLink').textContent = authUrl;
		$('authLink').href = authUrl;
		$('authLinkBox').classList.remove('hidden');
		const btn = $('authBtn');
		btn.href = authUrl;
		btn.classList.remove('btn-disabled');
		addLog('已生成新的模型认证链接，点「打开模型认证页面」即可打开', 'ok');
	} else {
		addLog('重新生成失败：' + ((data && data.error) || '未知错误'), '');
	}
});

$('credBtn').addEventListener('click', async () => {
	const u = $('credUser').value.trim();
	const p = $('credPass').value;
	if (!u || !p) return;
	saveCreds(u, p);
	hideCredBox();
	addLog('已提交管理员账号，继续写入模型配置…', 'wait');
	await api('/api/settings/system/license/gate/onboard/start', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ username: u, password: p }),
	});
	if (!pollTimer) pollTimer = setInterval(pollStatus, 2500);
});

$('termsOpen').addEventListener('click', function (e) {
	e.preventDefault();
	openTerms();
});

$('termsClose').addEventListener('click', closeTerms);

$('termsModal').addEventListener('click', function (e) {
	if (e.target === $('termsModal')) closeTerms();
});

$('termsAgree').addEventListener('click', function () {
	closeTerms();
	const c = $('termsCheck');
	if (!c.checked) {
		c.checked = true;
		c.dispatchEvent(new Event('change'));
	}
});

$('termsCheck').addEventListener('change', async function (e) {
	if (!e.target.checked) {
		state.termsAccepted = false;
		applyTermsGate();
		return;
	}
	const { ok } = await api('/api/settings/system/license/gate/consent', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: '{}',
	});
	if (!ok) {
		e.target.checked = false;
		setMsg('msg3', '保存同意记录失败，请重试', 'err');
		return;
	}
	state.termsAccepted = true;
	applyTermsGate();
	addLog('已同意《模型接入使用条款》，开始配置模型…', 'ok');
	const saved = loadCreds();
	if (saved) {
		startOnboarding(saved.username, saved.password);
	} else {
		showCredBox('请填写管理员账号，用于把模型写入工作台。');
		startOnboarding();
	}
	if (!pollTimer) pollTimer = setInterval(pollStatus, 2500);
});

$('skipBtn').addEventListener('click', async () => {
	$('skipBtn').disabled = true;
	addLog('正在跳过自动配置…', 'wait');
	const { ok } = await api('/api/settings/system/license/gate/onboard/skip', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: '{}',
	});
	if (ok) {
		clearInterval(pollTimer);
		pollTimer = null;
		clearCreds();
		addLog('已跳过，正在进入工作台（模型可稍后手动配置）', 'ok');
		setTimeout(loadApp, 600);
	} else {
		$('skipBtn').disabled = false;
		addLog('跳过失败，请重试', '');
	}
});

$('retryBtn').addEventListener('click', async () => {
	hideMsg('msg3');
	addLog('重新尝试…', 'wait');
	await api('/api/settings/system/license/gate/onboard/retry', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
	if (!pollTimer) pollTimer = setInterval(pollStatus, 2500);
});

setTimeout(reveal, 8000);

boot().catch((e) => {
	reveal();
	setMsg('msg1', '初始化失败：' + e.message + '（可点击刷新授权状态重试）', 'err');
});

/* 已授权且已初始化时，允许直接进入（右上角隐藏入口） */
window.addEventListener('keydown', (e) => {
	if (e.key === 'Escape' && state.licensed && state.initialized) loadApp();
});
</script>
</body>
</html>
`;
}

/* ------------------------------------------------ no-model-service 变体
 * 不含内置模型服务（codebuddy / 8001）的安装包：引导页去掉“3 · 模型自动配置”整步，
 * 流程为「1 软件授权 → 2 管理员账号 → 进入工作台」，不出现模型接入条款与模型配置说明。
 */
function buildNoModelScript(entry) {
	const L = [
		'const ENTRY = ' + JSON.stringify(entry) + ';',
		'const $ = (id) => document.getElementById(id);',
		'const state = { licensed: false, initialized: false };',
		'function setMsg(el, text, kind) { const node = $(el); node.textContent = text; node.className = "msg " + (kind || "info"); }',
		'function hideMsg(el) { const node = $(el); if (node) node.className = "msg hidden"; }',
		'function setStep(n) {',
		'	document.querySelectorAll(".step-pill").forEach((p) => { const i = Number(p.dataset.step); p.classList.toggle("active", i === n); p.classList.toggle("done", i < n); });',
		'	document.querySelectorAll(".pane").forEach((p) => p.classList.toggle("hidden", p.id !== "pane" + n));',
		'}',
		'async function api(path, options = {}) {',
		'	const res = await fetch(path, { credentials: "include", ...options });',
		'	const text = await res.text();',
		'	let data = null;',
		'	try { data = text ? JSON.parse(text) : null; } catch { data = { error: text }; }',
		'	return { ok: res.ok, status: res.status, data };',
		'}',
		'function loadApp() {',
		'	const gateStyle = document.getElementById("gate-style");',
		'	if (gateStyle) gateStyle.remove();',
		'	document.documentElement.removeAttribute("style");',
		'	document.body.removeAttribute("style");',
		'	document.body.removeAttribute("class");',
		'	const s = document.createElement("script");',
		'	s.type = "module";',
		'	s.src = ENTRY;',
		'	document.body.innerHTML = \'<div id="root"></div>\';',
		'	document.body.appendChild(s);',
		'}',
		'function reveal() { const mask = document.getElementById("bootMask"); if (mask) mask.classList.add("hidden"); document.body.classList.add("ready"); }',
		'async function boot() {',
		'	const g = await api("/api/settings/system/license/gate");',
		'	const gate = g.data || {};',
		'	if (gate.status === "valid") {',
		'		state.licensed = true;',
		'		try { const st = await api("/api/auth/status"); state.initialized = !!(st.data && st.data.initialized); } catch {}',
		'		if (state.initialized) { loadApp(); return; }',
		'		reveal(); setStep(2); return;',
		'	}',
		'	reveal(); setStep(1);',
		'	setMsg("msg1", "授权状态：" + (gate.status === "expired" ? "授权已过期，请重新获取" : "未授权") + (gate.message ? "（" + gate.message + "）" : ""), "info");',
		'}',
		'async function continueAfterLicense() {',
		'	reveal();',
		'	let initialized = false;',
		'	try { const st = await api("/api/auth/status"); initialized = !!(st.data && st.data.initialized); } catch {}',
		'	state.initialized = initialized;',
		'	if (!initialized) { setStep(2); return; }',
		'	loadApp();',
		'}',
		'/* 步骤 1：软件授权 */',
		'$("copyCode").addEventListener("click", async () => {',
		'	const v = $("machineCode").value;',
		'	try { await navigator.clipboard.writeText(v); $("copyCode").textContent = "已复制"; }',
		'	catch { $("machineCode").select(); document.execCommand("copy"); $("copyCode").textContent = "已复制"; }',
		'	setTimeout(() => ($("copyCode").textContent = "复制"), 1600);',
		'});',
		'$("refreshBtn").addEventListener("click", () => boot());',
		'let pickedFile = null;',
		'const drop = $("drop");',
		'const fileInput = $("fileInput");',
		'drop.addEventListener("click", () => fileInput.click());',
		'drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });',
		'drop.addEventListener("dragleave", () => drop.classList.remove("over"));',
		'drop.addEventListener("drop", (e) => {',
		'	e.preventDefault(); drop.classList.remove("over");',
		'	if (e.dataTransfer.files && e.dataTransfer.files[0]) pick(e.dataTransfer.files[0]);',
		'});',
		'fileInput.addEventListener("change", () => { if (fileInput.files[0]) pick(fileInput.files[0]); });',
		'function pick(file) {',
		'	pickedFile = file;',
		'	$("fileName").textContent = file.name + "  (" + Math.max(1, Math.round(file.size / 1024)) + " KB)";',
		'	$("installBtn").disabled = false;',
		'	hideMsg("msg1");',
		'}',
		'$("installBtn").addEventListener("click", async () => {',
		'	if (!pickedFile) return;',
		'	$("installBtn").disabled = true;',
		'	setMsg("msg1", "正在校验并安装授权文件…", "info");',
		'	const fd = new FormData();',
		'	fd.append("license", pickedFile, pickedFile.name);',
		'	const { ok, data } = await api("/api/settings/system/license/gate/install", { method: "POST", body: fd });',
		'	if (ok && data.status === "valid") {',
		'		setMsg("msg1", "授权成功，正在继续…", "ok");',
		'		setTimeout(continueAfterLicense, 700);',
		'	} else {',
		'		setMsg("msg1", (data && (data.error || data.message)) || "授权失败，请检查文件是否与本机机器码匹配", "err");',
		'		$("installBtn").disabled = false;',
		'	}',
		'});',
		'/* 步骤 2：管理员账号 */',
		'$("adminBtn").addEventListener("click", async () => {',
		'	const username = $("username").value.trim();',
		'	const password = $("password").value;',
		'	if (username.length < 3) return setMsg("msg2", "用户名至少 3 个字符", "err");',
		'	if (password.length < 8) return setMsg("msg2", "密码至少 8 位", "err");',
		'	$("adminBtn").disabled = true;',
		'	setMsg("msg2", "正在创建管理员…", "info");',
		'	const boot1 = await api("/api/auth/bootstrap", {',
		'		method: "POST",',
		'		headers: { "Content-Type": "application/json" },',
		'		body: JSON.stringify({ username, password }),',
		'	});',
		'	if (!boot1.ok) {',
		'		$("adminBtn").disabled = false;',
		'		return setMsg("msg2", (boot1.data && boot1.data.error) || "创建失败", "err");',
		'	}',
		'	await api("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username, password }) });',
		'	// 应用本体自带「新手引导」向导：这里直接把版本标成 1，避免装完又被向导拦一次',
		'	await api("/api/auth/onboarding", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ version: 1 }) });',
		'	state.initialized = true;',
		'	setMsg("msg2", "初始化完成，正在进入工作台…", "ok");',
		'	setTimeout(loadApp, 500);',
		'});',
		'setTimeout(reveal, 8000);',
		'boot().catch((e) => { reveal(); setMsg("msg1", "初始化失败：" + e.message + "（可点击刷新授权状态重试）", "err"); });',
	];
	return L.join(NL);
}

function stripModelConfigGate(html) {
	// 1) 去掉“3 · 模型自动配置”步骤条
	html = html.replace(/\s*<div class="step-pill" data-step="3">[^<]*<\/div>/, '');
	// 2) 去掉步骤 3 整块
	const p3Start = html.indexOf('<!-- 步骤 3：自动配置 -->');
	const p3End = html.indexOf('<!-- 条款全文 -->');
	if (p3Start >= 0 && p3End > p3Start) {
		// 保留 .card 的闭合 </div>（它在 <!-- 条款全文 --> 之前）
		const keep = html.slice(html.lastIndexOf('	</div>', p3End), p3End);
		html = html.slice(0, p3Start) + keep + html.slice(p3End);
	}
	// 3) 去掉《模型接入使用条款》弹层
	const modalStart = html.indexOf('<!-- 条款全文 -->');
	const footIdx = html.indexOf('<div class="foot" id="foot">');
	if (modalStart >= 0 && footIdx > modalStart) html = html.slice(0, modalStart) + html.slice(footIdx);
	// 4) 换掉引导页脚本（只保留 授权 → 管理员 → 进入工作台）
	const entry = (html.match(/const ENTRY = "([^"]+)";/) || [])[1];
	if (!entry) throw new Error('no-model 引导页：未找到 ENTRY');
	const sStart = html.indexOf('<script type="module">');
	const sEnd = html.lastIndexOf('</script>');
	if (sStart < 0 || sEnd < sStart) throw new Error('no-model 引导页：未找到脚本块');
	html = html.slice(0, sStart) + '<script type="module">' + NL + buildNoModelScript(entry) + NL + html.slice(sEnd);
	return html;
}

function patchIndexHtml() {
	const backupPath = path.join(path.dirname(indexPath), 'app-original.html');
	const from = fs.existsSync(backupPath) ? backupPath : indexPath;
	const original = fs.readFileSync(from, 'utf8');
	if (!fs.existsSync(backupPath)) fs.writeFileSync(backupPath, original);
	let html = buildGateHtml(original);
	if (NO_MODEL_SERVICE) html = stripModelConfigGate(html);
	fs.writeFileSync(indexPath, html);
	console.log(
		'  [gate-page] index.html 已替换为授权引导页（原文件备份为 app-original.html）' +
			(NO_MODEL_SERVICE ? '，no-model-service 变体：已去掉模型自动配置' : '')
	);
}

patchConstants();
patchMcpTolerance();
patchPlaywrightBrowser();
patchLauncherRobustness();
patchLauncherPidFallback();
patchQrPublicAddress();
patchMigrateTolerance();
patchGateRoutes();
patchIndexHtml();
console.log('  patch-app 完成:', appDir);
