/**
 * 模型平台自动配置（同名流程 = 手动「新增 → 模型平台」）
 *
 * 手动等价操作：新增 → 选择模型平台 → 填名称 / API 地址 / API Key → 点「拉取模型」→ 勾选所有模型 → 保存
 *
 * 供 onboard.mjs 调用；单独成文件便于自动化测试（build/tools/test-platform.mjs）。
 */
import http from 'node:http';
import https from 'node:https';

/** 自动创建的平台名称 */
export const PLATFORM_NAME = '内置模型服务';
/** 优先设为默认的模型 */
export const DEFAULT_MODEL = 'deepseek-v4.1-flash';
/** 首选不可用时的回退顺序 */
export const FALLBACK_MODELS = ['deepseek-v4.1-flash', 'deepseek-v4-flash'];

function request(url, { method = 'GET', headers = {}, body, timeout = 60000, insecure = false } = {}) {
	return new Promise((resolve, reject) => {
		const mod = url.startsWith('https:') ? https : http;
		const req = mod.request(url, { method, headers, rejectUnauthorized: !insecure, timeout }, (res) => {
			const chunks = [];
			res.on('data', (c) => chunks.push(c));
			res.on('end', () => {
				const text = Buffer.concat(chunks).toString('utf8');
				let data = null;
				try {
					data = text ? JSON.parse(text) : null;
				} catch {
					data = text;
				}
				resolve({ status: res.statusCode || 0, headers: res.headers, data, text });
			});
		});
		req.on('timeout', () => req.destroy(new Error('请求超时')));
		req.on('error', reject);
		if (body !== undefined && body !== null) {
			const isRaw = typeof body === 'string' || Buffer.isBuffer(body);
			const payload = isRaw ? body : JSON.stringify(body);
			if (!isRaw && !headers['Content-Type']) req.setHeader('Content-Type', 'application/json');
			req.setHeader('Content-Length', Buffer.byteLength(payload));
			req.write(payload);
		}
		req.end();
	});
}

const bareUrl = (u) => String(u || '').trim().replace(/\/+$/, '').toLowerCase();
const errText = (res) => (res.data && res.data.error) || res.status;

/**
 * 从模型服务拉一次 /models，按 modality 剔除生成类模型（image-out / video-out …）。
 * 拉不到时原样返回，不影响平台配置。
 * @returns {Promise<string[]>}
 */
export async function filterChatModels(baseUrl, apiKey, modelIds, note) {
	try {
		const res = await request(`${String(baseUrl || '').trim().replace(/\/+$/, '')}/models`, {
			headers: apiKey ? { Authorization: `Bearer ${apiKey}` } : {},
			timeout: 15000,
		});
		const entries = res.data && Array.isArray(res.data.data) ? res.data.data : null;
		if (!entries) return modelIds;
		const nonChat = new Set();
		for (const entry of entries) {
			if (!entry || typeof entry !== 'object') continue;
			const modality = typeof entry.modality === 'string' ? entry.modality : '';
			if (/-out$/i.test(modality)) nonChat.add(String(entry.id || ''));
		}
		if (!nonChat.size) return modelIds;
		const kept = modelIds.filter((id) => !nonChat.has(String(id)));
		if (!kept.length) return modelIds;
		noteSafe(note, `已跳过 ${modelIds.length - kept.length} 个生成类模型（文生图 / 文生视频）`);
		return kept;
	} catch {
		return modelIds;
	}
}

function noteSafe(note, text) {
	try {
		if (typeof note === 'function') note(text, 'ok');
	} catch {}
}

/**
 * 在 ReAgent 中配置内置模型服务为一个「模型平台」，并启用全部模型。
 *
 * @param {object} opts
 * @param {string} opts.appBase   https://127.0.0.1:8787
 * @param {string} opts.baseUrl   模型服务地址，如 http://127.0.0.1:8001/codebuddy/v1
 * @param {string} opts.apiKey    模型服务 API Key
 * @param {string} [opts.name]    平台名称，默认「内置模型服务」
 * @param {(t:string,k?:string)=>void} [opts.note] 进度回调
 * @returns {Promise<{platformId:string, modelIds:string[], defaultModel:string, created:boolean, removedLegacy:number}>}
 */
export async function configureModelPlatform({
	cookie,
	appBase,
	baseUrl,
	apiKey,
	name = PLATFORM_NAME,
	note = () => {},
}) {
	if (!cookie) throw new Error('缺少工作台登录会话，无法配置模型平台');
	const api = (p) => `${appBase}/api/settings/agent/models${p}`;
	const opts = (method, body) => ({ method, headers: { Cookie: cookie }, body, insecure: true });

	const platformBody = (extra = {}) => ({
		name,
		description: '安装包自动配置',
		baseUrl,
		apiKey,
		protocol: 'openai-completions',
		// 平台级能力：全部模型自动勾选「图片」（多模态）
		support: ['text', 'image'],
		maxTokens: 32768,
		contextWindow: 262144,
		...extra,
	});

	// 已存在同一地址的平台？直接更新，避免重名冲突
	const listRes = await request(api('/platforms'), opts('GET'));
	const platforms = ((listRes.data && listRes.data.platforms) || []).filter(Boolean);
	const existing = platforms.find((p) => bareUrl(p.baseUrl) === bareUrl(baseUrl)) || null;

	// 1) 拉取模型（= 点「拉取模型」）
	const preview = await request(
		api('/platforms/preview'),
		opts('POST', platformBody(existing ? { id: existing.id } : {}))
	);
	if (preview.status >= 400) throw new Error('拉取模型失败：' + errText(preview));
	const modelIds = Array.isArray(preview.data && preview.data.modelIds) ? preview.data.modelIds : [];
	if (!modelIds.length) throw new Error('拉取模型失败：模型服务未返回可用模型');
	note(`已拉取 ${modelIds.length} 个模型`, 'ok');

	// 1.1) 剔除「生成类」媒体模型（文生图 / 文生视频，modality 以 -out 结尾）：
	// 它们只能在模型服务管理面板的「多媒体」页使用，混进聊天模型列表只会让用户选到用不了的模型。
	const chatModelIds = await filterChatModels(baseUrl, apiKey, modelIds, note);

	// 2) 保存平台（1.0.x 起平台模型列表用 models 数组提交，且必须给出组内默认模型）
	const modelEntries = chatModelIds.map((model) => ({
		model,
		protocol: 'openai-completions',
		support: ['text', 'image'],
		maxTokens: 32768,
		contextWindow: 262144,
	}));
	let defaultModelName = null;
	for (const wanted of FALLBACK_MODELS) {
		if (chatModelIds.includes(wanted)) {
			defaultModelName = wanted;
			break;
		}
	}
	if (!defaultModelName) defaultModelName = chatModelIds[0];

	const payload = platformBody({ models: modelEntries, defaultModelId: defaultModelName });
	const saved = existing
		? await request(api(`/platforms/${encodeURIComponent(existing.id)}`), opts('PATCH', { ...payload, apiKey: '' }))
		: await request(api('/platforms'), opts('POST', payload));
	if (saved.status >= 400) throw new Error('保存模型平台失败：' + errText(saved));
	const platform = (saved.data && saved.data.platform) || existing || {};
	const platformId = platform.id;
	if (!platformId) throw new Error('保存模型平台失败：未返回平台 ID');
	note(`${existing ? '已更新' : '已创建'}模型平台：${name}（${chatModelIds.length} 个模型全部启用）`, 'ok');

	// 3) 默认模型：把该平台的默认模型同时设为全局默认
	const modelsRes = await request(api(''), opts('GET'));
	if (modelsRes.status >= 400) throw new Error('读取模型列表失败：' + errText(modelsRes));
	const allModels = (modelsRes.data && modelsRes.data.models) || [];
	const platformModels = allModels.filter((m) => m.platformId === platformId && m.enabled !== false);
	if (!platformModels.length) throw new Error('模型平台下没有可用模型');
	let preferred = null;
	for (const wanted of FALLBACK_MODELS) {
		preferred = platformModels.find((m) => m.model === wanted || m.name === wanted);
		if (preferred) break;
	}
	if (!preferred) preferred = platformModels[0];
	const setModel = await request(
		api(`/platforms/${encodeURIComponent(platformId)}/default-model`),
		opts('PUT', { modelId: preferred.id })
	);
	if (setModel.status >= 400) note('设置默认模型失败，可在模型管理中手动选择：' + errText(setModel));
	const setGlobal = await request(api(`/platforms/${encodeURIComponent(platformId)}/default`), opts('POST', {}));
	if (setGlobal.status >= 400) {
		note('设为默认平台失败，可在模型管理中手动选择：' + errText(setGlobal));
	} else {
		note(`默认模型：${preferred.model || preferred.name}`, 'ok');
	}

	// 4) 清理旧版本写入的单个模型（同地址），避免列表重复
	let removedLegacy = 0;
	try {
		const legacy = allModels.filter((m) => !m.platformId && bareUrl(m.baseUrl) === bareUrl(baseUrl));
		for (const m of legacy) {
			const del = await request(api(`/${encodeURIComponent(m.id)}`), opts('DELETE'));
			if (del.status < 400) removedLegacy += 1;
		}
		if (removedLegacy) note(`已清理 ${removedLegacy} 个旧版单模型配置`, 'ok');
	} catch (error) {
		note('清理旧模型配置失败（不影响使用）：' + (error instanceof Error ? error.message : String(error)));
	}

	note(`模型服务地址：${baseUrl}`, 'ok');
	return {
		platformId,
		modelIds: chatModelIds,
		defaultModel: preferred.model || preferred.name,
		defaultModelId: preferred.id,
		created: !existing,
		removedLegacy,
	};
}
