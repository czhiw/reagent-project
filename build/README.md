# Reagent Windows 安装包构建说明

把 `reagent-20261026.zip`（Linux/通用分发包）打包成 Windows 一键安装的 `.exe`。

产物：`release/Reagent-Setup-<版本>-x64.exe`（约 110 MB，安装后约 800 MB）

---

## 1. 打进去的运行时

| 组件 | 版本 | 位置（安装后） | 用途 |
|------|------|----------------|------|
| Node.js | 22.23.4 (win-x64) | `runtime\node\node.exe` | 服务端 / 启动器 / 迁移脚本 |
| Temurin JRE | 17.0.20.1 | `runtime\jre` | `workers\java\pdf-redaction\pdf-redaction.jar` |
| pi 编码代理 | @earendil-works/pi-coding-agent 1.4.0 | `runtime\pi\node_modules` | 服务端每轮对话 spawn 的 `pi` CLI |
| 应用本体 | reagent-web 0.1.0 | `app\` | dist / node_modules / workers / ssl / license |
| 启动脚本 | - | `bin\` | start/stop/open/env，见 `payload/bin` |

关键点：

1. **服务端会 spawn `pi`**（`PI_AGENT_COMMAND`，默认 `"pi"`），所以必须内置 pi CLI，
   由 `bin\pi.cmd` 用内置 node 调用，`bin\env.cmd` 把它写进 `PI_AGENT_COMMAND`。
2. **扩展依赖解析**：`app\extensions\dist\index.js` 直接 `import "@earendil-works/pi-ai"`
   等裸模块，安装时创建目录联接：
   `app\extensions\node_modules` → `runtime\pi\node_modules`（失败时回退为复制）。
   卸载程序会先 `rmdir` 掉这个联接，避免 `RMDir /r` 递归删掉 `runtime\pi`。
3. **Java 从 PATH 找**：服务端用 `spawn("java", ["-jar", ...])`，
   `bin\env.cmd` 把 `runtime\jre\bin` 放在 PATH 最前面。
4. **数据目录**：默认 `%LOCALAPPDATA%\Reagent\data`（原版默认是安装目录下的 `data`），
   由 `REAGENT_WEB_DATA_DIR` 指定，避免往 Program Files / 安装目录写数据。

## 2. 目录结构

```
build/
├── build-installer.ps1    一键重建脚本
├── installer/
│   ├── reagent.nsi        NSIS 安装脚本（Unicode / 简体中文）
│   └── payload/bin/*.*    启动脚本源码（会被复制进 stage\bin）
├── payload/README.txt     随安装包附带的使用说明
├── tools/
│   ├── nsis-src/...       便携版 makensis 3.05（来自 npmmirror 的 electron-builder-binaries）
│   ├── node/              Node.js 解压目录
│   ├── jre/               JRE 解压目录
│   ├── icon/reagent.ico   应用图标（由 make-icon.mjs 生成）
│   └── make-icon.mjs      生成多尺寸 ico
├── stage/                 打包暂存（app / runtime / bin / README.txt）
├── out/                   编译输出
└── tmp/                   下载缓存
```

## 3. 重建步骤（PowerShell）

```powershell
cd D:\code\48reagent-for-window
powershell -ExecutionPolicy Bypass -File build\build-installer.ps1
```

脚本做的事：

1. 解压 `reagent-20261026.zip` → `build\app\reagent`
2. `robocopy` 到 `build\stage\app`
3. 下载并解压 Node.js 22 / Temurin JRE 17（缓存在 `build\tmp`）
4. `npm install @earendil-works/pi-coding-agent@1.4.0` → `build\stage\runtime\pi`
   （使用 npmmirror，国内网络可用）
5. 生成图标、复制 `payload` 到 stage
6. `makensis /V2 installer\reagent.nsi`（约 4.5 分钟，LZMA 固实压缩单线程）

> 说明：本机 GitHub / sourceforge 访问受限，因此
> - NSIS 编译器取的是 npmmirror 上的 `electron-builder-binaries/nsis-3.0.5.0`
> - Node 用 nodejs.org，JRE 用清华 TUNA 的 Adoptium 镜像
> - curl 需要 `--ssl-no-revoke`（本机吊销列表离线）

## 4. 安装包行为

* 安装位置：`%LOCALAPPDATA%\Programs\Reagent`（**按用户安装，不需要管理员权限/无 UAC**）
* 组件：
  * Reagent 运行环境（必需）
  * 登录 Windows 时自动启动服务（默认勾选，写 `HKCU\...\Run`）
  * 创建桌面快捷方式（默认勾选）
* 快捷方式：启动 / 打开工作台 / 停止服务 / 重启服务 / 使用说明 / 数据目录 / 卸载
* 完成页可直接启动（`bin\start.vbs`：后台启动 + 等待 healthz + 打开浏览器）
* 卸载：先停服务（`launcher.mjs stop` → taskkill /T），再删文件、注册表、快捷方式；
  最后询问是否删除 `%LOCALAPPDATA%\Reagent`（默认保留；静默卸载 `/S` 一律保留）
* 端口占用检测：若 8787 已被监听，安装时会提示（不阻断）

## 5. 已知事项

* 安装包**未做代码签名**，用户首次运行会遇到 SmartScreen「Windows 已保护你的电脑」→
  「更多信息 → 仍要运行」。要消除提示需购买 OV/EV 证书并对 exe 签名（`signtool`）。
* 自签名证书 `ssl\cert.pem` 仅 CN=localhost、有效期至 2027-03-27，
  浏览器首次访问 `https://127.0.0.1:8787` 会提示证书不受信任。
* 服务端监听 `0.0.0.0:8787`，跨机器访问需自行放行防火墙。
* 未内置 Git / Python / ripgrep：属可选能力（pi 的 git 工具、工作台「Python 环境」）。
* 若同机已有一个 Reagent 实例占用 8787，新装的服务起不来 —— 先停旧实例，
  或设置环境变量 `WEB_PORT` 换端口。

---

# v0.2.0 变更（授权 + 内置 CodeBuddy + 全自动配置）

| 需求 | 实现位置 |
|---|---|
| 公司名称留空 | 安装包版本信息不再写 CompanyName / Publisher；应用默认企业名称置空（`Kc=""`） |
| 上传上限默认 1024MB | `yt={singleFileUploadMb:1024}` + 建表默认值（`patch-app.mjs`） |
| 授权页（机器码 + 上传授权 + 必须授权） | `dist/client/index.html` 整体替换为一页式引导（原文件备份 `app-original.html`） |
| 未授权不能进工作台 | 前端入口由引导页控制：未授权不加载 SPA 包 |
| 授权联系电话 | 授权页显示 `13247633232（微信同号）` |
| 集成 CodeBuddy2API | `codebuddy/`（安装到 `%LOCALAPPDATA%\Programs\Reagent\codebuddy`） |
| 授权后自动打开 CodeBuddy 并认证 | `bin/onboard.mjs`：/codebuddy/auth/start → 打开管理面板 + 认证页 |
| 自动生成 API 密钥 | `POST /api/keys` |
| 自动写入模型配置（模型名 auto） | `PATCH/POST /api/settings/agent/models`，baseUrl=`http://127.0.0.1:8001/codebuddy/v1`，protocol=`openai-completions` |

## 新增文件

```
build/tools/patch-app.mjs        应用定制补丁（上传上限 / 企业名称 / 授权网关接口 / 授权页）
build/tools/license-tool.mjs     授权工具：machine-code / keygen / sign
build/tools/授权工具说明.md       签发授权的完整说明（含私钥来源、排错）
build/payload/bin/onboard.mjs    本地引导服务（127.0.0.1:8799）：CodeBuddy 认证 → 密钥 → 模型配置
build/payload/bin/codebuddy-stop.cmd
build/installer/reagent.nsi      新增 codebuddy 打包、CodeBuddy 管理面板快捷方式、卸载停服务
```

## 服务端注入的授权网关接口（无需登录）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/settings/system/license/gate` | 返回 status / machineCode / message / onboarded |
| POST | `/api/settings/system/license/gate/install` | multipart 字段 `license`，安装授权文件 |
| ALL | `/api/settings/system/license/gate/onboard/:action` | 代理到本地引导服务（start/status/retry/reopen） |

## 首次使用流程（全自动，仅 CodeBuddy 登录需人工）

1. 安装 → 自动打开 `https://127.0.0.1:8787` 授权页
2. 复制机器码 → 获取授权文件 → 上传激活
3. 设置管理员账号密码
4. 自动：启动 codebuddy（127.0.0.1:8001）→ 打开管理面板与 CodeBuddy 认证页 → 用户登录 →
   自动生成 `sk-` 密钥 → 自动写入模型 `auto` → 自动进入工作台
5. 之后再次打开直接进入工作台（`data/onboarding.done` 标记）

## 构建注意

* 必须在 `build/app/reagent/license/public.key` 决定信任根（见 `tools/授权工具说明.md`）。
* `build-installer.ps1` 使用 `%SystemRoot%\System32\tar.exe`（PATH 里的 Git tar 会把 `D:\` 当成远端主机）。
* `tools/make-icon.mjs` 以脚本自身位置解析 stage 路径，可在任意工作目录运行。

## v0.2.1 增补：内置技能 + Python 运行时

* **内置 3 个默认技能**：`reagent-skill/skills.zip` → 安装目录 `skills\`；
  首次启动由 `bin/defaults.mjs` 同步到 `%USERPROFILE%\.agents\skills\`
  （只补缺失，不覆盖用户已有/修改过的同名技能）。
  `svg-diagram` / `plantuml-flowchart` / `skill-creator`。
* **内置 Python 3.12**：`runtime\python\`（嵌入式发行版 3.12.9 + pip），
  已按 `reagent-skill/requirements.txt` 预装 9 个包（python-docx / python-pptx /
  openpyxl / xlsxwriter / xlrd / htmldocx / pymupdf / pypdf / reportlab），
  由 `bin/env.cmd` 写入 `PYTHON_COMMAND` 并加入 PATH。
  构建期用 `pip install --target ... --platform win_amd64 --python-version 3.12 --only-binary=:all:`
  交叉安装（源：`build/tools/python/embed`）。
* 安装包体积 118MB → **171MB**（python 依赖约 93MB，pymupdf 占 54MB）。
* 校验：安装后 `GET /api/settings/agent/packages/python` 能看到 9 个包，
  `GET /api/settings/agent/skills` 能看到 3 个技能。

## 测试数据目录红线（2026-11-09 事故后加入）

**绝不要把 `%REAGENT_WEB_DATA_DIR%`（本机是 `D:\ReagentData66`）当作测试数据目录。**
v0.6.6 的 `tools/test-e2e-066.py` 曾用它当 `DATA`，脚本开头 `shutil.rmtree(DATA)`
把开发实例的真实数据（web.db、会话 jsonl、项目、附件）删干净，会话历史无法恢复。

* 测试专用路径约定：安装目录 `D:\ReagentTest<版本>`，数据目录 `D:\ReagentTestData<版本>`；
* 所有测试脚本必须先 `from _safedir import test_dir, rmtree_test`：
  名字不以 `ReagentTest` 开头、等于真实数据目录、或有 `web.lock`/`web.pid`、
  或含 `web.db + project/` 且无 `.reagent-test-dir` 标记 → 直接 `SystemExit(2)`；
* `python build/tools/selftest-safedir.py` 可自检守卫（应拦截 4 个真实目录、放行 2 个测试目录）；
* 真实数据想备份时，复制整个数据目录到 `D:\ReagentTestData<ver>` 之外的 `D:\Backup-*` 即可。

### 会话数据恢复
旧数据目录仍在时可用 `python build/tools/restore-old-sessions.py [--dry-run]`
增量并回当前数据目录（备份 web.db → 复制 project/<id> → INSERT OR IGNORE
projects/sessions/turns/session_attachments，旧 model_id 自动映射为当前默认模型）。

## 每日签到自动化（v0.6.7 起）

* 安装器装完直接注册两个 Windows 计划任务，用户无需点击：
  `ReAgent-WorkBuddy-Signin`（每天 09:00）、`ReAgent-WorkBuddy-GrowthPoll`（每 4 小时补签）。
  两个任务都 `StartWhenAvailable`，关机/睡眠错过会补跑；未登录 CodeBuddy 时静默跳过。
* 管理命令：`bin\workbuddy-signin.cmd [install-task|remove-task|status|auto|auto-poll|once|qoder|doctor]`
* 任务管理器：`bin\signin-task.mjs --ensure|--force|--remove|--status|--dry-run`；
  关闭自愈：`set REAGENT_SIGNIN_AUTOTASK=0`
* 日志：`<数据目录>\logs\signin.log`（每行一条 JSON）
* 启动自愈：`server-start.cmd` 每次启动执行 `signin-task.mjs --ensure`（任务被组策略删掉会自动补建）

## 安装包测试：不要在开发机跑，去 192.168.7.89

本机（开发机）就是 agent 的宿主，跑安装/卸载会连带把自己弄死，也可能改掉真实数据目录。
* 远程一键测试：`powershell -ExecutionPolicy Bypass -File build\tools\test-remote-installer.ps1`
  （参数 `-Computer 192.168.7.89 -User admin -Pass <密码>`，默认装到 `D:\ReagentTest67`、
  数据 `D:\ReagentTestData67`、端口 8779）
* 远程机器需先允许远程管理（任选其一）：开「文件和打印机共享」+管理共享 /
  `LocalAccountTokenFilterPolicy=1` / `Enable-PSRemoting -Force`
