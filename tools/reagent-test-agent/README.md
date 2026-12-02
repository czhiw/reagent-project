# ReAgent 打包验收测试 MCP 服务 · 使用说明

8787 工作台通过 MCP 调用 → **立即执行验收测试 → 同步返回报告全文**。
不设任何定时任务，不需要外部唤醒，也不需要子智能体会话参与。

设计演变记录见 [docs/plans/2026-11-11-reagent-test-agent-design.md](<../../docs/plans/2026-11-11-reagent-test-agent-design.md>)：
最初设计为异步信箱 + 定时唤醒（v0.1.0），后按需求改为纯同步（v0.2.0），定时任务已删除。

## 一、组成部分

| 文件 | 作用 |
|---|---|
| `server.py` | MCP stdio server（纯标准库）。`submit_test` 同步跑完测试并返回报告 |
| `run.cmd` | 8787 spawn 的启动器，绝对路径，固定用 dsh Python 3.12.14 |
| `queue.py` | 状态与报告存储：原子写、状态机、`O_EXCL` 锁 |
| `worker.py` | 验收执行器：抢锁 → running → 静态/隔离检查 → 写报告 → done/failed |
| `test-server.py` | 协议层单测（43 项） |
| `test-stdio.py` | 真实子进程 stdio 端到端（10 项） |
| `test-config.py` | mcp.json 配置合规验证（严格校验器等价实现） |
| `.agent-queue/inbox/` | 任务 JSON（`<uuid>.json`，历史留痕） |
| `.agent-queue/outbox/` | 报告 Markdown（`<uuid>.md`） |
| `.agent-queue/worker.lock` | 单执行者互斥锁（调用结束自动删除） |

## 二、8787 侧怎么用

配置已写入 `%USERPROFILE%\.agents\mcp\mcp.json`（**8787 重启后生效**），服务名 `reagent-test-agent`，`timeout: 300000`（5 分钟，覆盖隔离测试约 40 秒）。备份在同目录 `mcp.json.bak-reagent-test-agent-20261111`。

在 8787 的智能体对话里调用：

- `submit_test(version="0.6.9", scope="static", notes="…")` → **同步返回**，含 `state`、`summary`、`passed`/`total`、`allPassed`、`report`（Markdown 全文）、`id`
- `get_result(id="…")` → 按 id 复查历史任务，done 时返回报告全文
- `list_tests()` → 最近任务列表

`scope`：
- `static` 静态校验，约 0.5 秒
- `isolated` 隔离目录清理逻辑测试，约 40 秒
- `both` 两者，约 40 秒

有未通过项时返回 `isError: true`，便于 8787 侧一眼识别。**一次调用即完成，无轮询、无等待、无定时任务。**

## 三、检查项

**scope=static（10 项）**
1. `release\Reagent-Setup-<version>-x64.exe` 存在
2. 字节数 / SHA256 与 `release\版本说明-v<version>.md` 一致
3. `build\payload\bin` 与 `build\stage\bin` 关键脚本 hash 一致
4. `版本列表与功能更新总览.md` 声明的版本数与 `release/*.exe` 实际数一致
5. 总览已收录该版本
6. `landing\reagent.html` 下载版本与最新版一致（不一致只报告，不擅自改）

**scope=isolated（5 项）**
执行 `build\tools\test-v069-cleanup.py`（41 项断言）：脚本退出码、全部通过、无 FAIL 项、宿主监听仍存活、脚本存在。
该脚本只用 `build\tmp\ReagentTest69` 假目录 + 假端口 `59999`，结束自动清理，绝不碰 8787/8001/8799 与真实数据目录。

## 四、手动执行 / 排错

```powershell
# 用与 8787 相同的方式起 server（stdin 逐行发 JSON-RPC 帧）
cmd /c D:\code\48reagent-for-window\tools\reagent-test-agent\run.cmd

# 手工处理 pending 队列（正常同步调用不产生 pending）
C:\Users\admin\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe worker.py
... worker.py --dry-run

# 重跑全部测试
C:\Users\admin\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe test-server.py
... test-stdio.py
... test-config.py
```

- 状态卡在 `running` 超过 30 分钟：下次调用会按遗留锁处理；也可手工删 `.agent-queue\worker.lock`
- 报告/任务文件均为 UTF-8；PowerShell 控制台把中文显示成 `??????` 是代码页假象，用 `read` 工具看文件正常
- **Python 版本敏感**：`C:\Python312` (3.12.1) 跑隔离脚本会在 S8 得到 40/41；dsh Python (3.12.14) 稳定 41/41。故 `run.cmd` 固定用后者，`worker.py` 用 `sys.executable` 保持一致

## 五、红线（内置在 worker 执行路径中，任何情况不得违反）

- 不运行任何安装/卸载 exe；不按 8787/8001/8799 端口杀进程；不按进程名全杀；不杀/重启宿主进程
- 不删除或覆盖真实数据目录 `D:\ReagentData66`
- 测试目录名必须以 `ReagentTest` 开头，删除前按 `build\tools\_safedir.py` 规则校验
- 真实安装级 E2E 只能在远程机 `192.168.7.89` 做，本机一律不做

## 六、已知限制

- 8787 的 MCP 调用有 `timeout` 上限（现设 300000ms）；若将来隔离测试变慢需同步调大
- 同步执行期间该 MCP server 阻塞，但 8787 侧一次调用拿全结果，不影响其它 MCP 服务
- 项目无 `.git`，改动靠手工 `.bak` 备份
- 第二次构建后的 v0.6.9（`183,824,974` / `7F91D41A…`）是当前验收基准
- 真实安装级 E2E 仍未做，需远程机 192.168.7.89
