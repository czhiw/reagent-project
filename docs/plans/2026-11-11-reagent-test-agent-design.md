# ReAgent 打包测试子智能体 · 设计（2026-11-11）

> **v0.2.0 变更（2026-11-11 15:30，用户决定）**：**取消定时任务，改为 8787 通过 MCP 直接同步触发测试**。
> 用户原话：「测试不用设置定时任务，只需由 reagent 通过 mcp 触发就行」。
> 实施结果：定时任务 `schedule-ebee435d-…` 已删除；`submit_test` 现在同步执行测试并直接返回报告全文；
> `isolated`/`both` 也不再依赖外部会话，由 server 内的 `worker.run_task()` 直接跑。
> **下文第 I–VII 节记录的是 v0.1.0 异步方案的设计与决策过程，保留作历史依据；当前实现以本说明 + 第八节 + `tools/reagent-test-agent/README.md` 为准。**

状态：**v0.1.0 已实施并随后被 v0.2.0 同步方案取代**（原方案 A：异步信箱 + 定时唤醒）
相关背景见 `.memory/MEMORY.md`、`build/README.md`、`release/版本列表与功能更新总览.md`。

---

## 一、背景、目标与约束

**目标**：以后用 8787 工作台打包出 `Reagent-Setup-<version>-x64.exe` 后，把验收测试交给本会话的 Hunyuan 子智能体执行；8787 侧能「提交任务 / 取回报告」。

**探测到的事实**（2026-11-11 只读探测）：

| 项 | 结果 |
|---|---|
| 8787 服务 | `D:\本地使用工具\NodeJS\node.EXE C:\reagent\dist\server\index.js`（PID 34448），**未打补丁的原版 reagent-web** |
| 8001 模型服务 | `C:\Python312\python.exe web.py`，`/health` 返回 codebuddy2api 1.6.7；`/v1/models`、`/api/upstreams` 需认证（401） |
| MCP 配置 | `C:\Users\admin\.agents\mcp.json`（用户维护，3 个服务，UTF-8）与 `C:\Users\admin\.agents\mcp\mcp.json`（服务端自动生成默认值，407B，GBK 乱码） |
| MCP 校验器 `Bn()` | 顶层只允许 `mcpServers`（多一个键即 throw → 服务起不来）；command 模式白名单 `description/command/args/env/timeout`；url 模式 `description/url/headers/timeout`；bundle 内无 SSE / StreamableHTTP transport 实现 |
| 本会话宿主 | `DeepSeek Harness`，`DSH_WEB_URL=http://127.0.0.1:63081` 全路径 401、无公开 API 文档 |
| 本会话 | 由消息唤醒的一次性会话，**不是常驻 API**；模型 Tencent Hunyuan Hy |

**根本约束**：MCP server 是**被动**的，只能响应 8787 的 `tools/call`，无法反向唤醒本会话。因此「写个 MCP 服务让我当子智能体」中间必须有一个**桥**。

**四条路线评估**：

- A 异步信箱 + 定时唤醒 —— 真·本会话（同模型/同工具/同项目上下文），不碰宿主内部 API；代价分钟级延迟。**已选用**。
- B MCP server 内置独立 agent loop（走 8001 OpenAI 兼容接口）—— 同步低延迟，但那是另一个模型实例，且要自写工具沙箱、先解决 401。
- C 逆向 `127.0.0.1:63081` 注入消息 —— 最贴近「子智能体」，但 401 无文档、需拆 app.asar、属操纵宿主内部接口，风险最高。
- D MCP 只跑固定测试脚本、不调 LLM —— 最稳但不是子智能体。

**不可逾越的边界**（来自 `self-preservation` 铁律与 2026-11-09 事故）：

- 8787 自己监听 8787，安装器 `killall` 会按端口结束它 → **绝不运行真实安装/卸载 exe**
- 真实数据目录 `D:\ReagentData66` 不是测试素材
- 不按进程名全杀、不杀宿主进程
- 测试专用目录一律 `ReagentTest*`，删除前走 `_safedir` 校验

---

## 二、架构与组件

```
8787 工作台 / pi 智能体
   │  tools/call (stdio JSON-RPC)
   ▼
[MCP server]  tools/reagent-test-agent/server.py   ← 被动、无 LLM、无 shell 执行权
   │  原子写
   ▼
[队列]  D:\code\48reagent-for-window\.agent-queue\
          inbox/<uuid>.json     状态 + 参数
          outbox/<uuid>.md      报告全文
          worker.lock           单执行者互斥
   ▲
   │  schedule_create (target=new_once, 每 N 分钟)
   ▼
[定时桥]  一次唤醒 = 一条指令消息 → 打开/续用一个独立新会话
   │
   ▼
[我 / worker]  读 pending → 用全套工具执行验收 → 写 outbox → 回写状态
```

分工：MCP server 只做「登记 + 查询」，**不执行测试、不调用 LLM、不跑 shell**；真正的智能体工作全部在定时任务唤醒的会话里完成。这样 server 体积极小、无依赖、不会因 8787 的 MCP 超时被拖死。

队列放在工作区内（而非用户目录）：server 由 8787 spawn，工作目录不确定，因此**所有路径绝对硬编码**；worker 会话的工作目录固定为 `D:\code\48reagent-for-window`。

---

## 三、MCP 接口

刻意精简为 3 个 tool（YAGNI）：

| tool | 入参 | 行为 |
|---|---|---|
| `submit_test` | `version`（如 `0.6.9`）、`scope` 枚举 `static\|isolated\|both`、`notes` 可选 | 校验参数 → 生成 `<uuid>.json` 原子写入 `inbox/`（state=pending）→ 返回 `id` 与预计延迟 |
| `get_result` | `id` | 读 inbox 状态；done 时返回 outbox 报告全文 + 摘要；pending/running 返回状态与等待时长；不存在返回明确错误 |
| `list_tests` | 无 | 列出最近任务（id / version / state / 时间），便于 8787 对账 |

`version` 只做格式校验（数字点分），不拼接任意路径；`scope` 是白名单枚举。server **不接受任何路径类入参**。

**协议**：手写 MCP stdio（JSON-RPC 2.0，newline-delimited JSON），只响应 `initialize` / `tools/list` / `tools/call` / `ping`，纯 Python 标准库、无第三方依赖。理由：MCP 的 stdio 帧格式极简；用 `@modelcontextprotocol/sdk` 会增加 npm 安装与打包复杂度，自写更可控。

**配置落点**（必须严格合规，否则 8787 启动崩）：只往 `C:\Users\admin\.agents\mcp.json` 的 `mcpServers` 里加一条，且**顶层不得新增任何键**：

```json
"reagent-test-agent": {
  "description": "把打包验收测试交给 Hunyuan 子智能体异步执行",
  "command": "C:\\Windows\\System32\\cmd.exe",
  "args": ["/c", "D:\\code\\48reagent-for-window\\tools\\reagent-test-agent\\run.cmd"],
  "timeout": 30000
}
```

`run.cmd` 是薄封装（便于日后换 Python 路径），内部用绝对路径调 `server.py`。注意现有文件顶层有 `_disabled` 键——在未打补丁的原版校验器下它本身就会 throw；实施时只做最小改动，并提示用户这一既有风险，不擅自重构该文件。

---

## 四、状态机与错误处理

`inbox/<id>.json` 字段：`id, version, scope, notes, state, createdAt, claimedAt, finishedAt, summary, error`。

- 状态：`pending → running → done | failed | timeout`
- **原子写**：先写同目录 `.tmp`，再 `os.replace`；避免 worker 读到半截 JSON
- **幂等**：`get_result` 可反复调用；`submit_test` 每次生成新 uuid，不覆盖
- **超时**：`running` 超过 30 分钟无心跳，worker 判 `timeout` 并写原因
- **互斥**：worker 用 `O_CREAT|O_EXCL` 抢 `worker.lock`，退出时 `try/finally` 释放
- **失败留痕**：任何异常都写 `state=failed` + `error` 详情，绝不留悬挂 `running`；中途被杀也能靠 lock 时间戳与状态被下一次唤醒接手
- 报告统一写 `outbox/<id>.md`（Markdown，含逐项 PASS/FAIL、环境边界复核、未做项）

---

## 五、定时桥（给新会话的指令要点）

`schedule_create`，`target=new_once`（每次交付到同一个独立新会话，工作目录沿用 `D:\code\48reagent-for-window`），频率待定。

每次唤醒的 prompt 要点：

> 你是 ReAgent 打包验收子智能体。每次被唤醒**只**执行以下步骤：
> 1. 读 `D:\code\48reagent-for-window\.agent-queue\inbox` 下 `state=pending` 的 `*.json`（按 `createdAt` 升序）。
> 2. **若为空：输出「无待处理测试任务」并立即结束，不做其它任何动作**（控制开销）。
> 3. 抢 `worker.lock` → 置 `running` → 按 `scope` 执行：
>    - `static`：核对 `release\Reagent-Setup-<version>-x64.exe` 存在，字节数/SHA256 与 `release\版本说明-v<version>.md` 一致；`build\payload\bin` 与 `build\stage\bin` 脚本 hash 一致；`版本列表与功能更新总览.md` 版本数与 `release/*.exe` 实际数一致；`landing\reagent.html` 的 DOWNLOAD_URL / FILE_SIZE / SHA256 / 徽标版本是否与最新版同步（不一致只报告，不擅自改）。
>    - `isolated`：在 `build\tmp\ReagentTest*` 隔离目录复跑清理逻辑测试；不运行任何安装/卸载 exe。
>    - `both`：两者都做。
> 4. 报告写 `outbox\<id>.md`，回写 `state=done/failed` 与 `summary`。
> 5. `try/finally` 释放锁；异常写 `failed` + 错误详情，绝不留悬挂 `running`。
>
> **铁律**：不杀/重启宿主进程；不删除或覆盖真实数据目录 `D:\ReagentData66`；不按 8787/8001/8799 端口杀进程；不按进程名全杀；不运行任何安装/卸载 exe。测试目录名必须以 `ReagentTest` 开头，删除前校验。

---

## 六、测试方案（验证这套桥本身，不依赖定时任务）

1. **协议层**：直接向 `server.py` stdin 发 `initialize` / `tools/list` / `tools/call(submit_test,get_result,list_tests)` 帧，断言 JSON-RPC 响应与字段；断言非法 `scope`、非法 `version`、未知 tool 都返回结构化错误而非崩溃。
2. **端到端（手动）**：放一个 `pending` 任务 → 由本会话按第五节 prompt 手工跑一遍（等价 worker）→ 断言 `outbox/<id>.md` 存在且内容完整、`state=done`、`summary` 有值、`worker.lock` 已释放。
3. **配置合规**：把新增条目合并进 `mcp.json` 的副本，用 8787 校验器 `Bn()` 的等价规则验证（顶层仅 `mcpServers`、字段在白名单内），**不重启 8787 服务**。
4. **顺序**：先 1→2→3 全通过，**再**创建定时任务；避免一上来挂个未验证的自动循环。
5. 定时任务创建后，投递一个 `scope=static` 的真实小任务做一次实唤醒验收。

---

## 七、已知限制与未做项

- 分钟级延迟；8787 只能「提交 / 取结果」，无法与本会话实时多轮对话。
- 定时任务只在用户明确授权后创建；频率与启停由用户决定。
- 8787 是未打补丁原版，`mcp.json` 顶层多一个键即导致服务启动失败；配置改动必须最小且合规。
- 不做：`cancel_test`、指定任意测试脚本、把 server 打进安装包、LLM 调用、SSE/HTTP transport。
- 本机 8787/8001 为常驻开发实例，任何测试都不得触碰；真实安装级 E2E 仍需远程机 `192.168.7.89`。
- 项目**没有 `.git`**，本设计文档无法按 brainstorming 流程 commit；不擅自 `git init`。

---

## 八、实施清单

### v0.1.0（异步方案，已实施，随后被取代）

1. ✅ `tools/reagent-test-agent/server.py`（手写 MCP stdio，3 tools）+ `run.cmd`
2. ✅ `.agent-queue/{inbox,outbox}/` + `queue.py`（原子写 / 状态机 / O_EXCL 锁）+ `worker.py`
3. ✅ 测试：协议层 38/38（含一个真 bug：`list_tests` schema 无 `required` 导致 KeyError，已修）；stdio 端到端 10/10；手动端到端 static 10/10；`test-config.py` 14/15（唯一 NOTE 是不被加载的 `.agents\mcp.json` 顶层 `_disabled` 既有隐患）
4. ✅ 配置落点修正：**8787 实际加载 `%USERPROFILE%\.agents\mcp\mcp.json`**（bundle 常量 `so=K.join(es,"mcp")`、`$c=K.join(so,"mcp.json")`），不是 `.agents\mcp.json`。已备份并合并新条目，严格校验通过，未重启 8787。
5. ⏪ 曾创建定时任务 `schedule-ebee435d-…`（每 10 分钟）—— **v0.2.0 中已删除**，未触发过实唤醒。

### v0.2.0（当前实现：MCP 同步触发，2026-11-11 15:30 起）

1. ✅ 删除定时任务 `schedule-ebee435d-38e1-4833-ad3f-adc596b585e7`（`schedule_edit action=delete`）
2. ✅ `server.py` 改为同步：`submit_test` 直接调 `worker.run_task()`，返回 `state=done` + 报告全文 + `passed/total/allPassed`；有未通过项标 `isError`
3. ✅ `worker.py` 新增 `run_task(task)` 同步入口；`scope_isolated` 改为真实执行 `build\tools\test-v069-cleanup.py` 并解析结果；`both` 正确合并 static + isolated 检查项
4. ✅ `run.cmd` 改用 dsh Python 3.12.14 启动（`C:\Python312` 3.12.1 会让隔离脚本 S8 得 40/41，3.12.14 稳定 41/41）；`worker.py` 用 `sys.executable` 保持一致
5. ✅ MCP `timeout` 由 30000 调到 **300000**（隔离测试实测约 40 秒，30 秒会超时）
6. ✅ 测试：协议层 **43/43**、stdio **10/10**、配置 **14/15**、真实 `run.cmd` 链路三 scope 全通过（static 10/10 0.5s、isolated 5/5 33s、both 15/15 33s，stderr 空、锁释放）
7. ✅ `tools/reagent-test-agent/README.md` 重写为同步版

### 实施期发现（需写进后续维护）

- **v0.6.9 有第二次构建**：12:20 重新出包（`183,824,974` 字节 / `7F91D41A…9FC8`），同步修了落地页漂移与 `diagnose.cmd` 编码。上一轮 dsh 测试针对的是 10:27 第一次构建（`183,794,321` / `EE215C8C…`）。验收报告以当前文件为准。
- **Python 版本敏感**：隔离脚本 S8（禁用 PowerShell 后的纯 ctypes 路径）在 3.12.1 下报 40/41（目录进程其实已被清理，`under={}` PASS），3.12.14 稳定 41/41。已通过固定解释器规避，未改被测脚本。
- 控制台显示 UTF-8 中文为 `??????` 是 PowerShell 代码页假象，`read` 工具看真实文件正常。
- 项目仍无 `.git`，备份靠手工 `.bak` 文件。
