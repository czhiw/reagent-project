import json, os, shutil, ssl, subprocess, time, urllib.request

ROOT = r'D:\code\48reagent-for-window\build\stage'
WORK = r'D:\code\48reagent-for-window\build\tmp'
HOME = os.path.join(WORK, 'hp1')
DATA = os.path.join(WORK, 'dp1')
PORT = '8776'
NODE = os.path.join(ROOT, 'runtime', 'node', 'node.exe')
PUB = os.path.join(ROOT, 'app', 'license', 'public.key')
BAK = os.path.join(WORK, 'pubkey.real.bak')
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
BASE = 'https://127.0.0.1:' + PORT
CB = 'http://127.0.0.1:8001'


def ok(l, c): print(('PASS ' if c else 'FAIL ') + l)


def req(path, data=None, cookie=None, base=BASE, timeout=30):
    h = {}; body = None
    if data is not None:
        body = json.dumps(data).encode(); h['Content-Type'] = 'application/json'
    if cookie: h['Cookie'] = cookie
    r = urllib.request.Request(base + path, data=body, headers=h)
    try:
        with urllib.request.urlopen(r, context=ctx, timeout=timeout) as resp:
            return resp.status, resp.headers, json.loads(resp.read().decode() or '{}')
    except urllib.error.HTTPError as e:
        txt = e.read().decode('utf8', 'replace')
        try: return e.code, e.headers, json.loads(txt or '{}')
        except Exception: return e.code, e.headers, {'raw': txt}


def cb(path, data=None, bearer=None):
    h = {}; body = None
    if data is not None:
        body = json.dumps(data).encode(); h['Content-Type'] = 'application/json'
    if bearer: h['Authorization'] = 'Bearer ' + bearer
    r = urllib.request.Request(CB + path, data=body, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode() or '{}')
    except urllib.error.HTTPError as e:
        txt = e.read().decode('utf8', 'replace')
        try: return e.code, json.loads(txt or '{}')
        except Exception: return e.code, {'raw': txt}


shutil.rmtree(HOME, ignore_errors=True)
shutil.rmtree(DATA, ignore_errors=True)
os.makedirs(HOME)

# 授权：临时换上测试密钥对公钥 + 已签发授权文件（结束时还原）
shutil.copy(PUB, BAK)
shutil.copy(os.path.join(WORK, 'testkeys', 'public.key'), PUB)
os.makedirs(os.path.join(DATA, 'license'), exist_ok=True)
shutil.copy(os.path.join(WORK, 'test-license.json'), os.path.join(DATA, 'license', 'license.lic'))

wrapper = os.path.join(WORK, 'start_p1.cmd')
with open(wrapper, 'w', encoding='ascii', newline='\r\n') as fh:
    fh.write('@echo off\r\nset "WEB_PORT=%s"\r\nset "REAGENT_WEB_DATA_DIR=%s"\r\nset "USERPROFILE=%s"\r\nset "HOME=%s"\r\ncall "%s\\bin\\server-start.cmd"\r\n'
             % (PORT, DATA, HOME, HOME, ROOT))

env = dict(os.environ, WEB_PORT=PORT, REAGENT_WEB_DATA_DIR=DATA, USERPROFILE=HOME, HOME=HOME)
outf = open(os.path.join(WORK, 'rl_p1.log'), 'wb')
subprocess.run(['cmd', '/c', wrapper], env=env, stdout=outf, stderr=subprocess.STDOUT, timeout=500)
outf.close()

for _ in range(30):
    time.sleep(2)
    try:
        with urllib.request.urlopen(CB + '/health', timeout=3) as r:
            h = json.loads(r.read()); break
    except Exception:
        h = None
print('  模型服务:', h.get('version') if h else 'FAILED')

req('/api/auth/bootstrap', {'username': 'admin', 'password': 'admin123'})
s, hh, _ = req('/api/auth/login', {'username': 'admin', 'password': 'admin123'})
cookie = hh.get('Set-Cookie', '').split(';')[0]

s, keydata = cb('/api/keys', {'name': 'reagent-auto'}, bearer='admin123')
api_key = (keydata.get('key') or {}).get('key')
print('  生成 API Key:', (api_key or 'FAILED')[:10], '…', s)
ok('拿到模型服务 API Key', bool(api_key))

s, models = cb('/codebuddy/v1/models', bearer=api_key)
ids = [m['id'] for m in (models.get('data') or [])]
print('  模型服务模型数:', len(ids), ids[:3], '…')
ok('模型服务返回模型列表', len(ids) > 0)

# 先造一条“旧版单模型配置”，验证会被清理
st, _, legacy_res = req('/api/settings/agent/models', {
    'name': 'deepseek-v4-flash', 'model': 'deepseek-v4-flash', 'baseUrl': CB + '/codebuddy/v1',
    'apiKey': api_key, 'protocol': 'openai-completions', 'support': ['text', 'image'],
    'maxTokens': 32768, 'temperature': 0.7, 'contextWindow': 262144, 'description': '旧配置', 'isDefault': True,
}, cookie=cookie)
print('  造旧配置:', st, legacy_res.get('error', 'ok'))
ok('授权生效（模型接口可用）', st < 400)

script = os.path.join(WORK, 'run_platform.mjs')
with open(script, 'w', encoding='utf8') as fh:
    fh.write('''
import { configureModelPlatform } from 'file:///D:/code/48reagent-for-window/build/stage/bin/model-platform.mjs';
const r = await configureModelPlatform({
  cookie: process.env.T_COOKIE,
  appBase: process.env.T_APP,
  baseUrl: process.env.T_CB + '/codebuddy/v1',
  apiKey: process.env.T_KEY,
  note: (t) => console.log('  -', t),
});
console.log('RESULT ' + JSON.stringify(r));
''')

env2 = dict(os.environ, T_COOKIE=cookie, T_APP=BASE, T_CB=CB, T_KEY=api_key, NODE_TLS_REJECT_UNAUTHORIZED='0')
res = subprocess.run([NODE, script], env=env2, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
print(res.stdout.strip())
if res.returncode != 0:
    print('STDERR:', res.stderr.strip()[:600])
result = None
for line in res.stdout.splitlines():
    if line.startswith('RESULT '):
        result = json.loads(line[7:])
ok('配置函数执行成功', result is not None)

s, _, plats = req('/api/settings/agent/models/platforms', cookie=cookie)
platforms = plats.get('platforms') or []
print('  平台:', [(p.get('name'), p.get('baseUrl'), p.get('modelCount')) for p in platforms])
p0 = next((p for p in platforms if p.get('name') == '内置模型服务'), {})
ok('已创建模型平台（内置模型服务）', bool(p0))
ok('平台地址正确', str(p0.get('baseUrl', '')).rstrip('/').endswith('/codebuddy/v1'))
ok('平台支持多模态 text+image', list(p0.get('support') or []) == ['text', 'image'])
ok('全部模型已启用（%d 个）' % len(ids), (p0.get('modelCount') or 0) == len(ids))
ok('平台默认模型 = deepseek-v4-flash', (result or {}).get('defaultModel') == 'deepseek-v4-flash' and p0.get('defaultModelId') == (result or {}).get('defaultModelId'))

s, _, mlist = req('/api/settings/agent/models', cookie=cookie)
models_now = mlist.get('models') or []
platform_models = [m for m in models_now if m.get('platformId') == p0.get('id')]
standalone = [m for m in models_now if not m.get('platformId')]
print('  平台模型数:', len(platform_models), '| 独立模型:', [m['name'] for m in standalone])
ok('平台下模型齐全且全部启用', len(platform_models) == len(ids) and all(m.get('enabled') is not False for m in platform_models))
ok('旧版单模型配置已清理', not standalone)
ok('全局默认模型可用', any(m.get('isDefault') and m.get('platformId') == p0.get('id') for m in models_now))
img = [m for m in platform_models if 'image' in (m.get('support') or [])]
print('  平台模型里支持图片的:', len(img), '/', len(platform_models))
ok('全部模型支持多模态（text+image）', len(img) == len(platform_models))

res2 = subprocess.run([NODE, script], env=env2, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
s, _, plats2 = req('/api/settings/agent/models/platforms', cookie=cookie)
ok('重复执行不产生重复平台', len(plats2.get('platforms') or []) == 1)

subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'server-stop.cmd')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
time.sleep(2)
subprocess.run(['cmd', '/c', os.path.join(ROOT, 'bin', 'codebuddy-stop.cmd')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
shutil.rmtree(HOME, ignore_errors=True)
shutil.rmtree(DATA, ignore_errors=True)
shutil.copy(BAK, PUB)
print('  已还原公钥')
