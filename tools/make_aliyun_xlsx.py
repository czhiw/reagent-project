# -*- coding: utf-8 -*-
"""生成《阿里云服务器配置价格对比.xlsx》
包含：配置 / 并发连接与每秒连接数 / 价格 / 阿里云安全防护等级
"""
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

wb = Workbook()
ws = wb.active
ws.title = "阿里云配置对比"

# ===================== 数据 =====================
plans = [
    dict(name="方案 B", cpu=2, mem=4, bw="5 Mbps", disk="100 G",
         conc="1,000 ~ 2,000", cps="约 300 ~ 600", qps="约 1,500 ~ 3,000",
         yr=2075.64, yr2=3919.44),
    dict(name="方案 C", cpu=4, mem=8, bw="5 Mbps", disk="100 G",
         conc="3,000 ~ 6,000", cps="约 800 ~ 1,500", qps="约 4,000 ~ 8,000",
         yr=3075.89, yr2=5293.72),
]
for p in plans:
    p["m_yr"] = round(p["yr"] / 12, 2)
    p["m_yr2"] = round(p["yr2"] / 24, 2)
    p["pc"] = round(p["yr"] / p["cpu"], 2)
    p["pg"] = round(p["yr"] / p["mem"], 2)
    p["save"] = round(p["yr"] * 2 - p["yr2"], 2)
    p["savep"] = (p["yr"] * 2 - p["yr2"]) / (p["yr"] * 2)

# ===================== 样式 =====================
F = "微软雅黑"
title_font = Font(name=F, size=15, bold=True, color="1F4E79")
sub_font = Font(name=F, size=9, italic=True, color="808080")
hdr_font = Font(name=F, size=11, bold=True, color="FFFFFF")
hdr_fill = PatternFill("solid", fgColor="1F4E79")
hdr2_fill = PatternFill("solid", fgColor="2E75B6")
body_font = Font(name=F, size=10)
bold_font = Font(name=F, size=10, bold=True)
warn_font = Font(name=F, size=10, bold=True, color="C00000")
note_font = Font(name=F, size=9, color="404040")
sect_font = Font(name=F, size=11, bold=True, color="1F4E79")
label_fill = PatternFill("solid", fgColor="F2F2F2")
col_fills = [PatternFill("solid", fgColor="DDEBF7"),
             PatternFill("solid", fgColor="E2EFDA")]
best_fill = PatternFill("solid", fgColor="C6E0B4")
perf_fill = PatternFill("solid", fgColor="FFF2CC")
lim_fill = PatternFill("solid", fgColor="FCE4D6")
diff_fill = PatternFill("solid", fgColor="F8CBAD")
sec_free = PatternFill("solid", fgColor="E2EFDA")
sec_l2 = PatternFill("solid", fgColor="DDEBF7")
sec_l3 = PatternFill("solid", fgColor="FFF2CC")
sec_l4 = PatternFill("solid", fgColor="F8CBAD")
thin = Side(style="thin", color="B4C6E7")
bd = Border(left=thin, right=thin, top=thin, bottom=thin)
ctr = Alignment(horizontal="center", vertical="center", wrap_text=True)
lft = Alignment(horizontal="left", vertical="center", wrap_text=True)
MONEY = '¥#,##0.00'

LAST = len(plans) + 1


def put(row, col, val, font=body_font, fill=None, align=ctr, fmt=None):
    c = ws.cell(row=row, column=col, value=val)
    c.font = font
    c.alignment = align
    c.border = bd
    if fill:
        c.fill = fill
    if fmt:
        c.number_format = fmt
    return c


def merge_text(row, text, font, align=lft, height=20):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=LAST)
    c = ws.cell(row=row, column=1, value=text)
    c.font = font
    c.alignment = align
    ws.row_dimensions[row].height = height


def section(row, text):
    merge_text(row, text, sect_font, lft, 24)


# ===================== 标题 =====================
merge_text(1, "阿里云服务器配置 / 连接能力 / 价格 / 安全防护对照表", title_font, ctr, 32)
merge_text(2, "价格来源：阿里云（官方报价）　币种：人民币 CNY　报价方式：包年包月　性能与安全数据为经验估算，最终以阿里云官网为准",
           sub_font, ctr, 18)

r = 3

# ===================== 一、主表 =====================
section(r, "一、配置 / 连接能力 / 价格")
r += 1

put(r, 1, "项目", hdr_font, hdr_fill)
for i, p in enumerate(plans):
    put(r, 2 + i, "%s（%d核 %dG）" % (p["name"], p["cpu"], p["mem"]), hdr_font, hdr_fill)
ws.row_dimensions[r].height = 26
r += 1

rows = [
    ("CPU", lambda p: "%d 核（vCPU）" % p["cpu"], "s"),
    ("内存", lambda p: "%d GiB" % p["mem"], "s"),
    ("带宽", lambda p: p["bw"], "s"),
    ("系统盘", lambda p: p["disk"], "s"),
    # 性能：静态页
    ("静态页并发连接数（同一时刻保持的连接）", lambda p: p["conc"], "perf"),
    ("静态页每秒新建连接数 CPS（每秒新握手数）", lambda p: p["cps"], "perf"),
    ("静态页每秒请求数 QPS（HTML/CSS/JS/图片总请求）", lambda p: p["qps"], "perf"),
    ("受 5 Mbps 限制 · 实际每秒可交付页面数", lambda p: "≈ 0.6 页/秒（≈36 页/分钟）", "lim"),
    ("受 5 Mbps 限制 · 实际每秒总请求数（每页约 20 个资源）", lambda p: "≈ 12 请求/秒", "lim"),
    # 价格
    ("包年价（元/年）", lambda p: p["yr"], "m"),
    ("两年价（元/2年）", lambda p: p["yr2"], "m"),
    ("折合月价 · 按年付（元/月）", lambda p: p["m_yr"], "m"),
    ("折合月价 · 按2年付（元/月）", lambda p: p["m_yr2"], "m"),
    ("每核年价（元/核·年）", lambda p: p["pc"], "m"),
    ("每GiB内存年价（元/GiB·年）", lambda p: p["pg"], "m"),
]
lower_better = {
    "每核年价（元/核·年）", "每GiB内存年价（元/GiB·年）",
    "折合月价 · 按年付（元/月）", "折合月价 · 按2年付（元/月）",
}

for name, fn, typ in rows:
    is_perf, is_lim = typ == "perf", typ == "lim"
    put(r, 1, name, bold_font,
        perf_fill if is_perf else (lim_fill if is_lim else label_fill), lft)
    vals = [fn(p) for p in plans]
    best = vals.index(min(vals)) if (name in lower_better and typ == "m") else None
    for i, v in enumerate(vals):
        if is_perf:
            fill = perf_fill
        elif is_lim:
            fill = lim_fill
        else:
            fill = best_fill if i == best else col_fills[i]
        bold = is_perf or is_lim or i == best
        put(r, 2 + i, v, bold_font if bold else body_font, fill, ctr,
            MONEY if typ == "m" else None)
    ws.row_dimensions[r].height = 24 if (is_perf or is_lim) else 22
    r += 1

merge_text(r, "注：绿色底纹为价格最优值；黄色 = 服务器自身处理能力；橙色 = 受 5 Mbps 带宽封顶后的真实值（两档相同）。",
           note_font, lft, 24)
r += 1

# ===================== 二、连接数口径说明 =====================
r += 1
section(r, "二、「每秒多少个连接」三种口径 —— 别混为一谈")
r += 1

put(r, 1, "术语", hdr_font, hdr2_fill)
put(r, 2, "含义", hdr_font, hdr2_fill)
put(r, 3, "本例数值（5 Mbps + 300 KB 页面）", hdr_font, hdr2_fill)
ws.row_dimensions[r].height = 26
r += 1

terms = [
    ("并发连接数\nConcurrent",
     "同一瞬间服务器上保持打开的连接总数（keep-alive 长连接会一直占着）",
     "方案 B 1,000~2,000；方案 C 3,000~6,000", perf_fill),
    ("每秒新建连接数\nCPS",
     "每秒钟新建立的 TCP/TLS 握手次数，考验 CPU（每次握手都吃算力）",
     "方案 B 约 300~600/秒；方案 C 约 800~1,500/秒", perf_fill),
    ("每秒请求数\nQPS / RPS",
     "每秒处理的 HTTP 请求数，一个网页 = 1 个 HTML + 多个 CSS/JS/图片",
     "方案 B 约 1,500~3,000/秒；方案 C 约 4,000~8,000/秒", perf_fill),
    ("带宽上限（真实瓶颈）",
     "5 Mbps ÷ 8 = 625 KB/s，页面 300 KB 时每秒只能送出约 0.6 个页面",
     "≈ 0.6 页/秒 ≈ 12 个资源请求/秒（两档完全相同）", lim_fill),
]
for name, mean, val, fill in terms:
    put(r, 1, name, bold_font, label_fill, ctr)
    put(r, 2, mean, body_font, None, lft)
    put(r, 3, val, bold_font, fill, ctr)
    ws.row_dimensions[r].height = 34
    r += 1

merge_text(r, "一句话：服务器能扛 1,500~8,000 QPS，但 5 Mbps 带宽每秒只放得出去约 12 个请求 —— "
              "所以纯网页场景下先撞的是带宽墙，升 CPU 基本无感。若要提升「每秒连接数」，"
              "顺序是：图片压缩 + gzip → 静态资源上 CDN → 提升带宽，最后才是升配置。",
           warn_font, lft, 36)
r += 1

# ===================== 三、安全防护等级 =====================
r += 1
section(r, "三、阿里云可提供的安全防护等级（WAF / DDoS 等）")
r += 1

put(r, 1, "防护等级", hdr_font, hdr_fill)
put(r, 2, "典型产品组合", hdr_font, hdr_fill)
put(r, 3, "防护能力", hdr_font, hdr_fill)
ws.row_dimensions[r].height = 26
r += 1

levels = [
    ("L1 · 基础版\n（免费，开箱即用）",
     "DDoS 基础防护（免费自动开启）\n安全组 / 网络 ACL\n云安全中心 免费版\n免费 DV SSL 证书\n操作审计 ActionTrail（90 天）",
     "抗常规小流量 DDoS（大陆地域最高 5 Gbps 清洗，超出即黑洞封禁）\n端口与源 IP 访问控制\n木马/病毒检测、漏洞与基线提示\nHTTPS 加密传输",
     "¥0\n（含在 ECS 内）", sec_free),
    ("L2 · 标准版\n（有后台/登录的站点必备）",
     "L1 全部 + \nWAF 3.0 基础版 或 高级版\n云安全中心 防病毒版",
     "防 SQL 注入、XSS、命令执行等 OWASP Top 10\nCC 攻击防护 / 频率限制、IP 黑白名单\n网页防篡改、弱口令检测",
     "量级约 ¥1 万 ~ 3 万/年", sec_l2),
    ("L3 · 增强版\n（电商 / 支付 / 会员体系）",
     "L2 全部 + \nWAF 3.0 企业版\nDDoS 原生防护 或 高防 IP\n云安全中心 企业版\n云防火墙",
     "0day 虚拟补丁、Bot 管理、API 安全\n百 Gbps 级 DDoS 清洗，IP 不变\n主机入侵防御、勒索防护\n南北向 + 东西向微隔离",
     "量级约 ¥5 万 ~ 15 万/年", sec_l3),
    ("L4 · 合规版\n（政企 / 金融 / 医疗）",
     "L3 全部 + \n堡垒机（运维审计）\n数据库审计 / 敏感数据保护\nKMS 密钥管理\n等保 2.0 三级合规方案",
     "运维操作录屏留痕、SQL 全审计\n数据脱敏与密钥托管\n满足等保 2.0 三级测评要求\n安全专家服务 + 应急响应",
     "量级约 ¥15 万/年起", sec_l4),
]
for lv, prod, cap, cost, fill in levels:
    put(r, 1, lv, bold_font, fill, ctr)
    put(r, 2, prod, body_font, fill, lft)
    put(r, 3, cap + "\n\n参考成本：" + cost, body_font, fill, lft)
    ws.row_dimensions[r].height = 96
    r += 1

merge_text(r, "⚠ 安全产品的版本划分与价格随阿里云政策调整，上表成本仅为量级参考，下单前请以阿里云官网「产品价格」页为准；"
              "WAF 无长期免费版（仅可申请试用），DDoS 基础防护和云安全中心免费版为默认赠送。",
           note_font, lft, 30)
r += 1

# ===================== 四、两个方案配哪一档 =====================
r += 1
section(r, "四、两档服务器建议搭配的安全等级")
r += 1

put(r, 1, "服务器", hdr_font, hdr2_fill)
put(r, 2, "建议安全等级", hdr_font, hdr2_fill)
put(r, 3, "理由 / 加购项", hdr_font, hdr2_fill)
ws.row_dimensions[r].height = 26
r += 1

combo = [
    ("方案 B（2 核 4G）", "L1 基础版（免费）\n有后台则升到 L2 入门",
     "轻量站点、日 PV < 2 万，被攻击概率低；\n优先加：免费 SSL + 云安全中心免费版 + 安全组收敛端口；\n预算允许再上 WAF 基础版防注入与 CC。"),
    ("方案 C（4 核 8G）", "L2 标准版起步\n有交易/会员 → L3 增强版",
     "承载多站点或业务系统，数据价值更高；\n优先加：WAF 高级版 + 云安全中心企业版；\n若做过等保 → 堡垒机 + 数据库审计（L4）。"),
]
for srv, lv, why in combo:
    put(r, 1, srv, bold_font, label_fill, lft)
    put(r, 2, lv, bold_font, sec_l2, ctr)
    put(r, 3, why, body_font, None, lft)
    ws.row_dimensions[r].height = 64
    r += 1

# ===================== 五、价差 =====================
r += 1
section(r, "五、价差与性价比")
r += 1

put(r, 1, "2年付相对年付节省", bold_font, diff_fill, lft)
for i, p in enumerate(plans):
    put(r, 2 + i, "省 ¥%s（%.2f%%）" % (format(p["save"], ",.2f"), p["savep"] * 100),
        bold_font, diff_fill, ctr)
ws.row_dimensions[r].height = 22
r += 1

A, B = plans
diffs = [
    ("C 相对 B（按年付）", B["yr"] - A["yr"], B["yr"] / A["yr"] - 1, False),
    ("C 相对 B（按2年付）", B["yr2"] - A["yr2"], B["yr2"] / A["yr2"] - 1, False),
    ("2年付 vs 年付 · 方案 B", A["yr2"] / 2 - A["yr"], (A["yr2"] / 2) / A["yr"] - 1, True),
    ("2年付 vs 年付 · 方案 C", B["yr2"] / 2 - B["yr"], (B["yr2"] / 2) / B["yr"] - 1, True),
]
for name, d, pct, is_save in diffs:
    put(r, 1, name, bold_font, diff_fill, lft)
    if is_save:
        txt = "每月省 ¥%s（%.2f%%）" % (format(abs(d), ",.2f"), abs(pct) * 100)
    else:
        txt = "贵 ¥%s（%+.2f%%）" % (format(abs(d), ",.2f"), pct * 100)
    put(r, 2, txt, body_font, diff_fill, ctr)
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=LAST)
    ws.row_dimensions[r].height = 22
    r += 1

# ===================== 六、结论 =====================
r += 1
section(r, "六、结论")
r += 1
concl = [
    ["连接能力",
     "服务器侧：方案 C 的并发连接约为方案 B 的 3 倍（3,000~6,000 vs 1,000~2,000），CPS 约 2~2.5 倍，"
     "QPS 约 2~2.7 倍。但两者带宽同为 5 Mbps，纯网页实际只能送出约 0.6 页/秒、12 个请求/秒，"
     "此时升级配置收效有限。"],
    ["价格",
     "方案 B 绝对价格最低（¥2,075.64/年）；方案 C 贵 ¥1,000.25/年（+48.19%），"
     "单位算力成本（每核 ¥768.97）反而比 B 低约 26%。"],
    ["安全",
     "两档都自带 L1 免费防护（DDoS 基础防护 5 Gbps + 安全组 + 云安全中心免费版 + 免费 SSL）。"
     "真正的门槛在 L2 起的付费层：WAF 用于 Web 攻击与 CC，DDoS 高防用于大流量清洗，"
     "云安全中心企业版/堡垒机用于合规。安全预算通常大于服务器本身，需单独核算。"],
    ["选型",
     "并发要求低、预算紧 → 方案 B + L1/L2 入门；多站点、跑数据库、要过等保或有交易 → 方案 C + L2/L3。"
     "安全上建议「先免费 L1 全开 → 再按是否被攻击/有无登录后台逐步加购」，不必一次性买齐。"],
]
for k, v in concl:
    put(r, 1, k, bold_font, label_fill, lft)
    put(r, 2, v, body_font, None, lft)
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=LAST)
    ws.row_dimensions[r].height = 56
    r += 1

# ===================== 七、注意事项 =====================
r += 1
merge_text(r, "■ 注意事项", warn_font, lft, 20)
r += 1
notes = [
    "1. 两档服务器价格均来自阿里云官方报价，为包年包月价格，不含公网流量超额费、快照存储费、镜像/授权等其他费用；"
    "安全产品的版本与价格请以阿里云官网为准。",
    "2. 下单前务必核对：实例规格族（t 系列突发性能型 / e 系列共享型 / u1、c7 等企业级）、vCPU 是否独享、"
    "是否存在 CPU 积分与性能约束 —— 突发性能型的持续负载能力会显著低于标称值。",
    "3. 连接数指标为静态资源场景的经验估算（受页面体积、gzip、CDN、keep-alive 配置影响），精确值请以 wrk / ab 压测为准。",
    "4. 带宽 5 Mbps 需确认是「独享带宽」还是「按使用流量计费」；同时确认系统盘类型（ESSD PL0/PL1 或高效云盘）。",
    "5. DDoS 基础防护超阈值后会触发黑洞封禁（IP 一段时间不可访问），业务敏感场景需提前规划高防或原生防护。",
    "6. 首购优惠价与续费价通常不同，请确认续费是否同价；如为新人专享，则仅首单/首年有效。",
]
for t in notes:
    merge_text(r, t, note_font, lft, 28)
    r += 1

# ===================== 列宽 / 视图 =====================
ws.column_dimensions["A"].width = 34
ws.column_dimensions["B"].width = 40
ws.column_dimensions["C"].width = 46

ws.freeze_panes = "B4"
ws.sheet_view.showGridLines = False
ws.page_setup.orientation = "landscape"
ws.page_setup.fitToWidth = 1
ws.sheet_properties.pageSetUpPr.fitToPage = True

out = "阿里云服务器配置价格对比.xlsx"
wb.save(out)
print("saved:", out)
