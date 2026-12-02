# ReAgent 公网访问 · 手机 App 对接说明（v0.10.0 起）

## 一、整体链路

```
手机 App ──HTTPS──► reagent.ominibits.cn:200xx   （Let's Encrypt 正式证书）
                        │  Nginx
                        ▼
                   frps ── 隧道 ──► 用户电脑的 ReAgent（127.0.0.1:8787）
```

> 2026-12-01 起网关换用域名 `reagent.ominibits.cn` + Let's Encrypt 正式证书，
> **App 不再需要做证书 pinning**（系统信任链即可校验）。

每台用户电脑都会分到一个**独立端口**，例如：

| 机器码前 12 位 | 公网地址 |
|---|---|
| `0b387ea62e2d` | `https://reagent.ominibits.cn:20000/` |
| （第二台机器） | `https://reagent.ominibits.cn:20001/` |

## 二、App 获取地址的方式（三选一，建议都支持）

### 1. 扫码（推荐）
ReAgent 授权/设置页的二维码内容 = 公网地址（局域网地址作为备选出现在同一列表里）。

App 扫码后得到 `https://reagent.ominibits.cn:200xx/`，直接作为 baseUrl。

> 本版起，`GET /api/settings/system/license/qrcode/addresses` 返回的列表**第一条就是公网地址**，
> 后面才是 `https://192.168.x.x:8787/` 这类局域网地址。

### 2. 手动输入地址
用户从桌面客户端**托盘菜单**能看到「公网地址：https://…」，点一下即复制。

### 3. 查询网关（按机器码）
```
GET http://reagent.ominibits.cn:8099/api/tunnel/status?machineCode=<128位机器码>
→ { "url": "https://reagent.ominibits.cn:20001/", "port": 20001, "enabled": true, "lastSeen": "..." }
```
适合「我的设备」列表刷新在线状态。机器码可从授权文件 `license.lic` 的 `code` 字段拿到。

## 三、App 端必须处理的技术点

| 项 | 说明 |
|---|---|
| **证书** | v0.10.2 起网关用 Let's Encrypt 正式证书（域名 `reagent.ominibits.cn`），**无需 pinning**。若仍想加固，可对 `reagent.ominibits.cn` 做指纹固定 |
| **WebSocket** | 工作台长连接是 `wss://<host>:<port>/ws`，走的是同一个端口，正常握手即可；断线要自动重连（建议指数退避） |
| **大文件** | 单文件上限 1024 MB；网关已配置 `client_max_body_size 1024m`，App 端建议分片上传 + 断点续传 |
| **局域网/公网自动切换** | 同一 WiFi 下优先用 `https://192.168.x.x:8787/`（更快），失败或超时 2 秒自动切公网地址 |
| **登录态** | 用 Cookie（`reagent_web_session`）或后续加的 API Key；切换地址时要重新登录或迁移 token |
| **超时设置** | 隧道首次连通约 1~3 秒，App 首包超时建议 ≥ 10 秒；上传下载超时按实际大小放宽 |

## 四、App 后续建议新增的功能（按优先级）

### P0（不做会很难用）
1. **设备列表**：机器码 → 名称/备注、公网地址、在线状态（轮询 `/api/tunnel/status`，建议 30~60 秒）
2. **地址记忆与自动切换**：保存「局域网地址 + 公网地址」，启动时择优
3. **证书指纹固定**：把网关证书指纹写死在 App，防中间人
4. **断线重连与错误提示**：区分「网关不通」「机器离线」「未授权」三种情况

### P1（体验提升）
5. **扫码绑定**：扫二维码后把「设备名 + 机器码 + 公网地址」存本地，支持重命名
6. **推送通知**：任务完成/失败提醒（需要 App 侧轮询会话状态或服务端推送）
7. **文件上传下载**：分片 + 进度 + 后台续传（1 GB 上限）
8. **多账号/多设备**：一台手机管理多台 ReAgent

### P2（后续服务端能力，需要我这边加接口）
9. **设备自助换端口 / 重置隧道 token**：`POST /api/tunnel/rotate`（暂未提供）
10. **授权状态同步**：网关侧校验用户授权是否有效，失效直接返回 403 页面（目前靠桌面端授权）
11. **扫码一次性 token**：二维码里带短时 token，App 用 token 换 session，避免明文地址被复用
12. **在线状态推送**：网关通过 WebSocket 把「设备上线/离线」推给 App（现在只能轮询）

## 五、现有接口速查（网关侧）

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/healthz` | 网关存活 |
| POST | `/api/tunnel/register` | 机器注册（桌面端用，App 不需要） |
| GET | `/api/tunnel/status?machineCode=` | **App 用**：查地址与在线状态 |
| POST | `/api/tunnel/heartbeat` | 桌面端心跳（App 不需要） |

工作台侧（经隧道访问，与局域网完全一致）：
- `GET /api/healthz`
- `GET /api/settings/system/license/qrcode/addresses`（公网地址排第一）
- 其余业务接口不变

## 六、需要 App 团队注意的两��坑

1. **端口会变**：如果用户在网关停用后重新注册，可能拿到新端口 —— 所以 App 不要把地址写死，扫码/查询为准
2. **端口不是 443**：`https://reagent.ominibits.cn:200xx/` 用的是非标准端口，证书本身与端口无关（可见），但要确保 App 的请求库允许非 443 的 HTTPS；若将来想走 443，需要改成「按 Host 分发」（子域名），那是下一步
