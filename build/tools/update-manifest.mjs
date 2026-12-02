/**
 * 生成在线升级清单（latest.json）并用 Ed25519 签名
 *
 * 用法：
 *   node build/tools/update-manifest.mjs \
 *     --exe release/Reagent-Setup-0.11.0-x64.exe \
 *     --key build/keys/update-private.pem \
 *     --base-url https://reagent.ominibits.cn/updates/ \
 *     --notes-file release/版本说明-v0.11.0.md \
 *     --out build/tmp/latest.json
 *
 * 清单结构（客户端用内置公钥验签，再校验 exe 的 sha256）：
 * {
 *   "version": "0.11.0",
 *   "minSupported": "0.9.0",
 *   "mandatory": false,
 *   "publishedAt": "2026-12-03T10:00:00Z",
 *   "notes": "…",
 *   "file": { "name": "...", "size": 527767936, "sha256": "...", "url": "https://…" },
 *   "signature": "<hex>"
 * }
 *
 * 签名内容（字段用 | 连接，顺序固定）：
 *   version|minSupported|mandatory|publishedAt|name|size|sha256
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';

const args = process.argv.slice(2);
function arg(name, fallback = undefined) {
	const i = args.indexOf(`--${name}`);
	if (i < 0) return fallback;
	const v = args[i + 1];
	return v === undefined || v.startsWith('--') ? fallback : v;
}

const exe = path.resolve(arg('exe') || (() => { throw new Error('缺少 --exe'); })());
const keyPath = path.resolve(arg('key', 'build/keys/update-private.pem'));
const baseUrl = (arg('base-url', 'https://reagent.ominibits.cn/updates/')).replace(/\/+$/, '') + '/';
const out = path.resolve(arg('out', 'build/tmp/latest.json'));
const notesFile = arg('notes-file');
const minSupported = arg('min-supported', '0.9.0');
const mandatory = String(arg('mandatory', 'false')).toLowerCase() === 'true';

if (!fs.existsSync(exe)) throw new Error(`安装包不存在：${exe}`);
const buffer = fs.readFileSync(exe);
const sha256 = crypto.createHash('sha256').update(buffer).digest('hex');
const name = path.basename(exe);
const m = name.match(/Reagent-Setup-(\d+\.\d+\.\d+)-x64\.exe$/i);
if (!m) throw new Error(`文件名不符合 Reagent-Setup-<x.y.z>-x64.exe：${name}`);
const version = m[1];

let notes = '';
if (notesFile && fs.existsSync(path.resolve(notesFile))) {
	const text = fs.readFileSync(path.resolve(notesFile), 'utf8');
	// 取「本次更新」一节，最长 4000 字
	const section = text.split(/\n##\s*/).find((part) => /^\d*[一二三四五六七八九〇]、?本次|^本次/.test(part)) || text;
	notes = section.trim().slice(0, 4000);
}

const publishedAt = new Date().toISOString().replace(/\.\d+Z$/, 'Z');
const payload = [version, minSupported, String(mandatory), publishedAt, name, String(buffer.length), sha256].join('|');
const privateKey = crypto.createPrivateKey(fs.readFileSync(keyPath, 'utf8'));
const signature = crypto.sign(null, Buffer.from(payload, 'utf8'), privateKey).toString('hex');

const manifest = {
	version,
	minSupported,
	mandatory,
	publishedAt,
	notes,
	file: { name, size: buffer.length, sha256, url: baseUrl + name },
	signature,
};

fs.mkdirSync(path.dirname(out), { recursive: true });
fs.writeFileSync(out, JSON.stringify(manifest, null, 2), 'utf8');
console.log(`清单已生成：${out}`);
console.log(`  版本 ${version} | ${(buffer.length / 1048576).toFixed(1)} MiB | sha256 ${sha256.slice(0, 16)}…`);
console.log(`  签名 ${signature.slice(0, 24)}…`);
