# -*- coding: utf-8 -*-
"""在总览文档里插入 v0.6.9 一行（避免 heredoc 破坏反斜杠）。"""
import io

PATH = 'release/版本列表与功能更新总览.md'
BS = '\\'

row = (
    '| **v0.6.9** | 修复 | **「不能打开要写入的文件: runtime\\git\\usr\\bin\\bash.exe」**（v0.6.8 回归）。'
    '根因两条：① 安装前清理用的是**旧安装目录**自带的 `bin\\killall.cmd`，v0.6.4 及更早没有这个脚本，'
    '走 `Else` 分支只结束 `CodeBuddy2API.exe` / `python.exe`，node / bash / java 全放过；'
    '② `killall.cmd` 按路径结束进程只靠 PowerShell(WMI)，被企业策略/EDR 拦掉后静默失败，'
    '而按端口只能覆盖 8787/8001/8799 —— **孤儿 `bash.exe` 不监听端口**，于是文件一直被占用。'
    '（v0.6.5 修的是监听 8001 的 python.exe，同一根因在 bash 上再次出现。）'
    '<br>**修复（4 处）**：'
    '① 新增 `bin\\killbypath.py`（纯 ctypes，无 PowerShell/WMI）—— `--kill` 用 EnumProcesses + '
    'QueryFullProcessImageNameW 按路径结束安装目录下的全部进程；`--unlock` 用 '
    '`CreateFileW(GENERIC_WRITE, FILE_SHARE_READ)` 探测全目录 exe/dll/jar/node（约 360 个），'
    '把仍被占用的**改名成 `*.reagent-old`**（运行中的镜像允许改名），保证 NSIS 能写入新文件；'
    '`--cleanup` 清理上次遗留。跳过自身运行目录（`runtime\\py311`）与 junction，'
    '并跳过安装程序进程（`REAGENT_KILL_GUARD_PID`）；'
    '② `killall.cmd` 升到 v3：停服务 → 清理遗留 → 三轮（端口 / PowerShell 路径 / ctypes 路径）→ '
    '改名兜底 → 无 Python 时按镜像名兜底（仅当镜像确在安装目录）→ 等端口释放；'
    '③ NSIS 新增 `ReagentPreCleanInstallDir` 宏：把**安装包自带**的 killall.cmd + killbypath.py 解到 '
    '`$PLUGINSDIR` 后执行，位置在 `SEC_CORE` 第一条 `File` 之前（卸载区开头也跑），不再依赖旧安装目录；'
    '④ `.onInit` 的老分支只保留 `CodeBuddy2API.exe`，去掉 `taskkill /IM node.exe|bash.exe|java.exe|python.exe` '
    '这类按镜像名的兜底——它会在全新安装/普通升级时误杀用户正在运行的其它 Node / Python / Git bash 进程。'
    '<br>顺带修正 `bin\\diagnose.cmd` 关键文件检查（`codebuddy\\CodeBuddy2API.exe` → `codebuddy\\run.py`）。'
    '<br>验证（假安装目录实测）：目录内运行的 python.exe + bash.exe 被全部结束；只跑 `--kill`（不经 PowerShell）同样生效；'
    '被目录外进程锁住的 `bash.exe` 成功改名后可写入新文件；自身 `runtime\\py311` 0 残留；`--cleanup` 清理成功；'
    'killall.cmd 为 GBK+CRLF（115 行，无孤立 LF/CR）。**未做安装级 E2E**（本机 8787/8001 是当前开发实例）。'
    '体积不变 175.3 MiB。 |\n'
)

with io.open(PATH, encoding='utf-8') as fh:
    text = fh.read()

anchor = '**未做安装级 E2E**（本机 8787/8001 为当前开发实例，安装器 `killall` 会中断，建议在 192.168.7.89 验收）。 |\n'
assert text.count(anchor) == 1, text.count(anchor)
text = text.replace(anchor, anchor + row)

with io.open(PATH, 'w', encoding='utf-8', newline='') as fh:
    fh.write(text)
print('inserted')
