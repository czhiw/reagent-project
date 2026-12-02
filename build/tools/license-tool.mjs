/**
 * Reagent 授权文件工具
 *
 * 生成密钥对 / 签发授权文件 / 查看本机机器码
 *
 * 用法（在内置 node 或系统 node 下均可运行）:
 *   node license-tool.mjs machine-code
 *       打印本机机器码（与工作台“授权”页面显示的 128 位十六进制一致）
 *
 *   node license-tool.mjs keygen --out ./keys
 *       生成 Ed25519 密钥对：keys/private.key、keys/public.key
 *       把 public.key 覆盖到安装目录 app/license/public.key 即成为新的信任根
 *
 *   node license-tool.mjs sign --key ./keys/private.key --code <机器码> \
 *        [--id LIC-0001] [--days 365] [--issue 2026-01-01T00:00:00Z] \
 *        [--expire 2027-01-01T00:00:00Z] [--extend ""] --out ./license.json
 *       签发授权文件（JSON），交给客户在授权页面上传
 *
 * 说明：授权文件字段为 id / code / issue / expire / extend / signature，
 *      签名算法 Ed25519，签名内容为 `${id} ${code} ${issue} ${expire} ${extend}`。
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { execFileSync } from 'node:child_process';

const args = process.argv.slice(2);
const cmd = args[0];

function arg(name, fallback = undefined) {
	const i = args.indexOf(`--${name}`);
	if (i < 0) return fallback;
	const v = args[i + 1];
	return v === undefined || v.startsWith('--') ? fallback : v;
}

function machineCode() {
	let system = '';
	if (process.platform === 'win32') {
		try {
			const out = execFileSync('reg.exe', ['query', 'HKLM\\SOFTWARE\\Microsoft\\Cryptography', '/v', 'MachineGuid'], {
				encoding: 'utf8',
				windowsHide: true,
			});
			system = (out.match(/MachineGuid\s+REG_SZ\s+([^\r\n]+)/i) || [])[1]?.trim() || '';
		} catch {}
	} else if (process.platform === 'linux') {
		for (const f of ['/etc/machine-id', '/var/lib/dbus/machine-id']) {
			try {
				system = fs.readFileSync(f, 'utf8').trim();
				if (system) break;
			} catch {}
		}
	}

	let disk = '';
	if (process.platform === 'win32') {
		const letter = (process.env.SystemDrive || 'C:').replace(':', '');
		const ps = ['-NoProfile', '-NonInteractive', '-Command'];
		const tryRun = (script) => {
			try {
				return execFileSync('powershell.exe', [...ps, script], { encoding: 'utf8', windowsHide: true })
					.split(/\r?\n/)
					.map((s) => s.trim())
					.find(Boolean) || '';
			} catch {
				return '';
			}
		};
		disk =
			tryRun(`Get-Partition -DriveLetter '${letter}' | Get-Disk | Select-Object -ExpandProperty SerialNumber`) ||
			tryRun(`Get-PhysicalDisk -DeviceNumber (Get-Partition -DriveLetter '${letter}').DiskNumber | Select-Object -ExpandProperty SerialNumber`);
	}

	if (!system || !disk) {
		throw new Error('无法读取本机机器信息（MachineGuid / 磁盘序列号）');
	}
	// 与主程序一致：字段之间用换行分隔
	return crypto.createHash('sha512').update(`system=${system}\ndisk=${disk}`, 'utf8').digest('hex');
}

function keygen() {
	const out = path.resolve(arg('out', './keys'));
	fs.mkdirSync(out, { recursive: true });
	const { publicKey, privateKey } = crypto.generateKeyPairSync('ed25519');
	const priv = privateKey.export({ type: 'pkcs8', format: 'pem' });
	const pub = publicKey.export({ type: 'spki', format: 'pem' });
	fs.writeFileSync(path.join(out, 'private.key'), priv, { mode: 0o600 });
	fs.writeFileSync(path.join(out, 'public.key'), pub);
	console.log(`私钥: ${path.join(out, 'private.key')}（妥善保管，勿外发）`);
	console.log(`公钥: ${path.join(out, 'public.key')}（覆盖到 app\\license\\public.key）`);
}

function sign() {
	const keyPath = path.resolve(arg('key', './keys/private.key'));
	const out = path.resolve(arg('out', './license.json'));
	const code = (arg('code') || '').trim().toLowerCase() || (() => { throw new Error('缺少 --code <机器码>'); })();
	if (!/^[0-9a-f]{128}$/.test(code)) throw new Error('机器码必须是 128 位十六进制字符串');

	const id = arg('id', `LIC-${new Date().toISOString().slice(0, 10).replace(/-/g, '')}-${Math.random().toString(36).slice(2, 8).toUpperCase()}`);
	const issue = arg('issue', new Date().toISOString().replace(/\.\d+Z$/, 'Z'));
	const days = Number(arg('days', '365'));
	const expire = arg('expire', new Date(Date.parse(issue) + days * 86400000).toISOString().replace(/\.\d+Z$/, 'Z'));
	const extend = arg('extend', '');

	// 与主程序一致：各字段用换行分隔（空 extend 也会留下末尾换行）
	const payload = [id, code, issue, expire, extend].join(String.fromCharCode(10));
	const privateKey = crypto.createPrivateKey(fs.readFileSync(keyPath, 'utf8'));
	const signature = crypto.sign(null, Buffer.from(payload, 'utf8'), privateKey).toString('hex');

	const license = { id, code, issue, expire, extend, signature };
	fs.writeFileSync(out, JSON.stringify(license, null, 2));
	console.log(`已签发授权文件: ${out}`);
	console.log(JSON.stringify({ id, issue, expire }, null, 2));
}

switch (cmd) {
	case 'machine-code':
		console.log(machineCode());
		break;
	case 'keygen':
		keygen();
		break;
	case 'sign':
		sign();
		break;
	default:
		console.log('用法: node license-tool.mjs <machine-code|keygen|sign> [选项]');
		process.exit(1);
}
