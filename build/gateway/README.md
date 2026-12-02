# ReAgent 公网网关（方案一：IP + 端口 + 自签证书）

```
Android App ──HTTPS──► 39.107.204.56:20000  (Nginx，TLS 由网关证书终止)
                              │
                              ▼
                      frps 30000-30099（仅 127.0.0.1）
                              ▲  frpc 主动连出（7000，TLS）
                              │
                       用户机器 ReAgent 127.0.0.1:8787
```

## 当前部署（39.107.204.56 / Ubuntu 24.04 / 域名 reagent.ominibits.cn）

| 组件 | 位置 | 说明 |
|---|---|---|
| frps | `/opt/rgtg/bin/frps`，systemd `rgtg-frps` | 监听 `7000`，只允许把后端映射到 `30000-30099` |
| 控制面 | `/opt/rgtg/control.py`，systemd `rgtg-control` | 监听 `0.0.0.0:8099`（Python stdlib + SQLite） |
| Nginx | `/etc/nginx/conf.d/rgtg-users/*.conf` | 每个用户一个 `listen 443 ssl; server_name u<端口>.域名`（另有 `rgtg-gateway.conf` 放默认 404 + 控制面 API） |
| 证书 | `/etc/letsencrypt/live/reagent.ominibits.cn/` | **泛域名证书** `*.reagent.ominibits.cn` + 主域名（DNS-01 / `certbot-dns-aliyun`，RSA + ISRG Root X1），2027-03-02 到期，自动续期 |
| 数据 | `/opt/rgtg/data/gateway.db` | 机器码 ↔ 端口 ↔ token 台账 |
| 密钥 | `/opt/rgtg/data/{admin.key,frps.token,enroll.secret}` | **不要外泄**，enroll 已打进安装包 |

## 必须在阿里云安全组放行

| 端口 | 用途 |
|---|---|
| `7000/tcp` | frpc 接入（用户机器 → 网关） |
| `8099/tcp` | 客户端注册/心跳（建议只允许必要来源 IP） |
| `20000-20099/tcp` | 用户公网访问入口（手机 App） |
| `80/tcp` | **仅证书续期时临时使用**（certbot standalone）；平时可不放行（续期前用 `certbot --nginx` 或临时开放） |

> 未放行时表现为：客户端 `bin\tunnel.mjs --ensure` 报「注册失败」，或隧道连上但手机连 `https://IP:200xx` 超时。

## 控制面 API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/healthz` | 存活检查 |
| POST | `/api/tunnel/register` | `{machineCode, enroll, version}` → 分配端口，返回 `url/port/backendPort/token/frps*` |
| POST | `/api/tunnel/heartbeat` | `{machineCode, token}` |
| GET | `/api/tunnel/status?machineCode=` | 查询某台机器的公网地址与在线状态 |
| GET | `/api/tunnel/config?machineCode=&token=` | 给 frpc 拉配置（token 校验） |
| GET | `/api/admin/users?key=ADMIN_KEY` | 台账列表 |
| POST | `/api/admin/disable` | `{key, machineCode, enabled}` 停用/启用 |

`ADMIN_KEY`：`/opt/rgtg/data/admin.key`（本机当前值见部署输出）。

## 客户端行为（安装包内置）

1. `bin\tunnel.mjs --ensure`：读 `<数据目录>\license\license.lic` 的 `code`（机器码）→ 注册 → 生成
   `<数据目录>\frpc.toml` → 启动 `bin\frpc.exe` → 结果写 `<数据目录>\gateway.json`
2. 桌面客户端以 `--daemon` 常驻：60 秒心跳、frpc 掉线自动重拉
3. 工作台 `/api/settings/system/license/qrcode/addresses` 会**优先返回公网地址**，局域网地址保留
4. 托盘菜单显示「公网地址：https://…」，点一下复制

## 常用运维命令

```bash
systemctl status rgtg-frps rgtg-control nginx
tail -f /opt/rgtg/data/frps.log
curl -s "http://127.0.0.1:8099/api/admin/users?key=$(cat /opt/rgtg/data/admin.key)" | python3 -m json.tool
# 停用某台机器（端口配置自动移除）
curl -s -X POST http://127.0.0.1:8099/api/admin/disable -H 'Content-Type: application/json' \
  -d "{\"key\":\"$(cat /opt/rgtg/data/admin.key)\",\"machineCode\":\"<128位机器码>\",\"enabled\":false}"
```

## 扩容与调优

- 端口段扩大：改 `RGTG_PUBLIC_PORT_END` / `RGTG_BACKEND_PORT_END`（systemd 里加 `Environment=`），
  同时更新安全组与 `/opt/rgtg/conf/frps.toml` 的 `allowPorts`
- 带宽是瓶颈：单用户上传/下载走网关，按并发 × 峰值预估（建议 5~10 Mbps 起）
- `894 MB` 内存可支撑：nginx + frps + control 各占 10~30 MB

## 已知限制（MVP）

1. 用 **IP + 端口**，每个用户 URL 不同；没有域名/泛域名证书
2. frps 的 `auth.token` 是**全局**的，靠 `enroll` 口令 + 端口白名单兜底；
   后续可换 frps 插件或自研隧道做「一用户一凭据」
3. 注册接口是开放式的（带 enroll 口令），建议后续加：授权状态校验、注册频率限制、来源 IP 白名单
4. 未做「用户自助换端口 / 重置 token」界面


## 域名与证书（2026-12-01 起）

- 域名：`reagent.ominibits.cn` → A 记录 `39.107.204.56`；对外地址形如 `https://reagent.ominibits.cn:200xx/`
- 证书：`certbot certonly --standalone -d reagent.ominibits.cn --key-type rsa --preferred-chain "ISRG Root X1"`
  - **必须 RSA + ISRG Root X1**：默认 ECDSA / Root YE 链在部分 Windows Schannel 客户端握手失败
  - 续期钩子：`/etc/letsencrypt/renewal-hooks/deploy/reagent-gateway.sh`
    （`systemctl restart rgtg-control` 重新生成用户配置 + `nginx -t && systemctl reload nginx`）
  - 续期前若 80 端口未放行，先临时开安全组或改用 `--nginx` webroot
- **排障注意**：Windows 自带 `curl.exe` / `Invoke-WebRequest`（Schannel）访问会报 `code=000` /
  「基础连接已经关闭」，但 **Edge / Chrome / Android App 正常**（实测 Edge headless 返回
  `{"status":"ok"}`）。判定连通性请用浏览器、`openssl s_client` 或手机，不要用 Windows curl。

## 换域名 / 换网关地址

1. 改 systemd：`Environment=RGTG_PUBLIC_HOST=<新域名>`、`Environment=RGTG_LE_DIR=<新证书目录>`
2. `systemctl restart rgtg-control`（会用新主机名重写所有用户配置并 reload nginx）
3. 已装客户端会自动跟上：`tunnel.mjs --ensure` 每次都向网关要最新配置，
   host/端口/token 变化时自动重写 `frpc.toml` 并重启 frpc（v0.10.2 起）


## 泛域名 + 按 Host 分发（2026-12-02 起）

- 用户地址：**`https://u<公网端口>.reagent.ominibits.cn/`**（标准 443）
- 控制面：`https://reagent.ominibits.cn/api/…`（443 反代到 127.0.0.1:8099）
- 未知子域名：443 `default_server` → 404
- 旧端口（`200xx`）过渡期保留，环境变量 `RGTG_LEGACY_PORTS=0` 可关闭
- 证书续期：`certbot renew` 用 DNS-01（阿里云 RAM 账号 AccessKey 在 `/root/.secrets/aliyun.ini`，600），
  续期后 `/etc/letsencrypt/renewal-hooks/deploy/reagent-gateway.sh` 会重启控制面并 reload nginx
- 新增用户/换机器：控制面自动写 nginx conf 并 reload，无需手工
- 手工重建全部配置：`systemctl restart rgtg-control`（bootstrap 会重写所有 enabled 用户）
