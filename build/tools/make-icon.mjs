// Generates the Reagent application icon (reagent.ico) + a PNG preview.
// Usage: node tools/make-icon.mjs <outDir>
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BUILD_DIR = path.resolve(HERE, '..');
const STAGE_APP = path.resolve(process.env.STAGE_APP || path.join(BUILD_DIR, 'stage', 'app'));
const require = createRequire(path.join(STAGE_APP, 'package.json'));
const { createCanvas } = require('@napi-rs/canvas');

const outDir = path.resolve(process.argv[2] || path.join(BUILD_DIR, 'tools', 'icon'));
fs.mkdirSync(outDir, { recursive: true });

function drawIcon(size) {
	const s = size;
	const k = s / 256;
	const canvas = createCanvas(s, s);
	const ctx = canvas.getContext('2d');

	// background
	const bg = ctx.createLinearGradient(0, 0, s, s);
	bg.addColorStop(0, '#111c33');
	bg.addColorStop(1, '#0b1220');
	ctx.beginPath();
	const r = 56 * k;
	ctx.roundRect(4 * k, 4 * k, s - 8 * k, s - 8 * k, r);
	ctx.fillStyle = bg;
	ctx.fill();

	// subtle inner border
	ctx.lineWidth = Math.max(1, 3 * k);
	ctx.strokeStyle = 'rgba(148, 197, 255, 0.28)';
	ctx.stroke();

	// letter R
	ctx.fillStyle = '#ffffff';
	ctx.textAlign = 'center';
	ctx.textBaseline = 'middle';
	ctx.font = `700 ${Math.round(132 * k)}px "Segoe UI", Arial, sans-serif`;
	ctx.fillText('R', s / 2, s / 2 - 14 * k);

	// redaction bar
	const barW = 128 * k;
	const barH = 20 * k;
	const barX = (s - barW) / 2;
	const barY = 186 * k;
	const barGrad = ctx.createLinearGradient(barX, 0, barX + barW, 0);
	barGrad.addColorStop(0, '#2dd4bf');
	barGrad.addColorStop(1, '#38bdf8');
	ctx.beginPath();
	ctx.roundRect(barX, barY, barW, barH, barH / 2);
	ctx.fillStyle = barGrad;
	ctx.fill();

	return canvas;
}

// PNG file for docs / testing
const png256 = drawIcon(256).toBuffer('image/png');
fs.writeFileSync(path.join(outDir, 'reagent-256.png'), png256);

// ICO with multiple sizes (PNG compressed entries)
const sizes = [16, 24, 32, 48, 64, 128, 256];
const images = sizes.map((size) => ({ size, data: drawIcon(size).toBuffer('image/png') }));

const header = Buffer.alloc(6);
header.writeUInt16LE(0, 0);
header.writeUInt16LE(1, 2);
header.writeUInt16LE(images.length, 4);

let offset = 6 + images.length * 16;
const entries = [];
for (const image of images) {
	const entry = Buffer.alloc(16);
	entry.writeUInt8(image.size >= 256 ? 0 : image.size, 0);
	entry.writeUInt8(image.size >= 256 ? 0 : image.size, 1);
	entry.writeUInt8(0, 2);
	entry.writeUInt8(0, 3);
	entry.writeUInt16LE(1, 4);
	entry.writeUInt16LE(32, 6);
	entry.writeUInt32LE(image.data.length, 8);
	entry.writeUInt32LE(offset, 12);
	entries.push(entry);
	offset += image.data.length;
}

const ico = Buffer.concat([header, ...entries, ...images.map((image) => image.data)]);
fs.writeFileSync(path.join(outDir, 'reagent.ico'), ico);
console.log(`icon written: ${path.join(outDir, 'reagent.ico')} (${ico.length} bytes)`);
