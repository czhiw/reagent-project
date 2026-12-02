# -*- coding: utf-8 -*-
"""给 v0.6.9 版本说明补上 A / C 两项修正（保持反斜杠正确）。"""
import io

BS = chr(92)
PATH = 'release/版本说明-v0.6.9.md'

SECTION = """---

## 二·五、同版第二次构建补充的两项修正（A + C）

第一次构建（10:27）通过 dsh 隔离测试后，追加了两处非清理逻辑的修正并重新出包（12:20）。

### A. 落地页同步到 v0.6.9

`landing/reagent.html` 之前停在 v0.6.5（`DOWNLOAD_URL` / `FILE_SIZE` / SHA256 / Hero 徽标 / 下载卡片 / FAQ 文件名），
落后 4 个版本。本次统一更新：

| 项 | 旧 | 新 |
|---|---|---|
| 安装包文件名（6 处） | `Reagent-Setup-0.6.5-x64.exe` | `Reagent-Setup-0.6.9-x64.exe` |
| Hero 徽标 / 下载卡片 | `v0.6.5` | `v0.6.9` |
| SHA256（2 处） | `3ba899d7…3973` | `7F91D41A…9FC8` |
| 文件大小 | `175 MB` | `175.3 MB` |
| 磁盘占用（技术规格 + FAQ） | 1080 MB / 800 MB | 1100 MB（安装后实测 1094 MB） |
| 数据目录 FAQ | 只写 `%LOCALAPPDATA%\\Reagent\\data` | 补充 v0.6.4 起可在向导里改到其它磁盘、升级自动沿用 |
| 安装步骤 | 「按向导点击下一步」 | 补充向导含「选择安装方式 / 数据目录」，从备份恢复选 `reagent-data-*.zip` |

同时把 `landing/downloads/` 下的安装包换成 0.6.9，删除旧的 0.6.5 包，并把 `landing/README.md`
里的示例常量、换版本说明（版本号现在出现在 5 处）一并对齐。

### C. `diagnose.cmd` 编码不一致

文件内容是 **GBK 字节**，但第二行写的是 `chcp 65001`（UTF-8）。
后果：诊断报告里所有中文（含检查项名称）按 UTF-8 解读而乱码，用户发回来的报告一半是乱码。

改为 `chcp 936`，与文件实际编码一致。构建期核对：

- GBK 可完整解码、UTF-8 不可解码（说明确实是 GBK 字节）
- CRLF 140 行、无孤立 LF
- 9 个检查项路径在 stage 里全部存在（含 `codebuddy\\run.py`）
- `build\\payload\\bin` 下其余 .cmd 均为 GBK+CRLF 或纯 ASCII，无同类问题

> 注：dsh 测试报告里说 `diagnose.cmd` 是「UTF-8 带 chcp 65001」，实际是「GBK 字节 + chcp 65001」，
> 结论（中文乱码）一致，只是根因描述反了。

---

"""

with io.open(PATH, encoding='utf-8') as fh:
    t = fh.read()

anchor = '---\n\n## 三、验证（本机实测，2026-11-11）'
assert t.count(anchor) == 1
t = t.replace(anchor, SECTION + '## 三、验证（本机实测，2026-11-11）')

with io.open(PATH, 'w', encoding='utf-8', newline='') as fh:
    fh.write(t)
print('inserted section 二·五')
