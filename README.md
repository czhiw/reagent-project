# ReAgent 智能体工作台

把 AI 智能体装进你的桌面：多模型接入、会话与项目管理、技能与工具扩展、MCP、
长期记忆与本地文档处理，全部运行在自己的电脑上。

- **Windows 桌面客户端**（Electron，含托盘 / 开机自启 / 按会话单实例 / 在线升级）
- **本地工作台服务**（Node 24，`127.0.0.1:8787`）
- **内置模型服务**（OpenAI 兼容，`127.0.0.1:8001`）
- **公网访问**：每台机器一条反向隧道，按机器码分配 `https://u<端口>.<域名>/`
- **授权**：机器码 + Ed25519 授权文件，本机留痕

## 目录结构

| 路径 | 说明 |
|---|---|
| `build/build-installer.ps1` | 一键打包脚本（内置 Node / JRE / Python / Git / pi / 模型服务 / frp） |
| `build/installer/reagent.nsi` | NSIS 安装器（数据目录选择、卸载备份、静默安装、证书信任） |
| `build/payload/` | 安装包内的脚本：启动/停止/诊断、公网隧道、在线升级、补丁注入 |
| `build/client/` | Electron 桌面客户端外壳 |
| `build/gateway/` | 公网网关（frps + Python 控制面 + Nginx 按 Host 分发 + 更新同步） |
| `build/tools/` | 补丁器、授权工具、图标生成、升级清单签名 |
| `release/` | 版本说明文档（安装包走 GitHub Releases，不入库） |
| `landing/` | 官网落地页 |

## 下载

最新安装包见 **Releases**（主版本 `Reagent-Setup-<ver>-x64.exe`）。
按主程序版本归档的目录：`release/v1.0.002/`。

## 无模型服务变体（内部代号「纯净版」）

`czhiw/reagent-pure`（本地 `D:\code\reagent-pure`）：
**主程序 + 全部运行环境，不含内置模型服务 / 算力（codebuddy、py311）与公网隧道（frpc、tunnel、update-agent）**。
对外与完整版**同一身份**（安装向导名称「Reagent 智能体工作台」、注册表 `HKCU\Software\Reagent`、
安装目录 `%LOCALAPPDATA%\Programs\Reagent`、卸载项都一样，界面里不出现「纯净版」字样），
产物同名 `Reagent-Setup-<ver>-x64.exe`、版本同线（当前 0.12.0）；两侧**不能并存**安装。
引导页只有「1 软件授权 → 2 管理员账号 → 进入工作台」（无模型自动配置）。
本仓库 `build/build-pure-installer.ps1` + `build/installer/reagent-pure.nsi` + `build/pure-bin/` 是它的构建源（两边保持一致）。

## 版本约定

- 新增功能 / 修复已发布版本的问题 → 升版本号
- 新版本开发中自测出的问题 → 同一版本号原地重建
- `release/` 只留最近 3 个安装包，历史说明文档全部保留

## 在线升级

客户端每 6 小时检查 `https://reagent.ominibits.cn/updates/latest.json`，
清单用 Ed25519 签名、安装包用 SHA256 校验；后台静默下载，完成后提示升级。

## 安全

仓库不含任何授权私钥、云厂商 AccessKey、网关凭据与用户数据；
`build/keys/`、`.memory/`、`build/payload/ssl/` 等均已排除。
