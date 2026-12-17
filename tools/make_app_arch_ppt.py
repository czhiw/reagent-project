# -*- coding: utf-8 -*-
"""生成《ReAgent × 手机App 打通 · 全过程架构设计原理》PPT"""
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.oxml.ns import qn

# ---- 配色（对齐 ReAgent 视觉规范）----
PRIMARY   = RGBColor(0x27, 0x6E, 0xF1)
PRIMARY_D = RGBColor(0x1B, 0x4F, 0xB8)
PRIMARY_S = RGBColor(0xED, 0xF3, 0xFF)
TEXT      = RGBColor(0x17, 0x20, 0x33)
TEXT_SOFT = RGBColor(0x52, 0x61, 0x75)
TEXT_MUTE = RGBColor(0x84, 0x91, 0xA3)
BG        = RGBColor(0xF7, 0xF9, 0xFC)
LINE      = RGBColor(0xDF, 0xE6, 0xEF)
WHITE     = RGBColor(0xFF, 0xFF, 0xFF)
GREEN     = RGBColor(0x2E, 0x9B, 0x68)
GREEN_S   = RGBColor(0xE8, 0xF6, 0xEF)
RED       = RGBColor(0xD6, 0x45, 0x45)
RED_S     = RGBColor(0xFB, 0xEC, 0xEC)
AMBER     = RGBColor(0xB8, 0x7A, 0x00)
AMBER_S   = RGBColor(0xFD, 0xF4, 0xE3)
PURPLE    = RGBColor(0x6D, 0x5C, 0xFF)
DARK      = RGBColor(0x10, 0x18, 0x2B)

FONT = "Microsoft YaHei"

prs = Presentation()
prs.slide_width  = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]

def slide(bg=BG):
    s = prs.slides.add_slide(BLANK)
    r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    r.fill.solid(); r.fill.fore_color.rgb = bg; r.line.fill.background()
    r.shadow.inherit = False
    return s

def _set_font(run, size, color, bold=False):
    f = run.font
    f.name = FONT; f.size = Pt(size); f.color.rgb = color; f.bold = bold
    f._rPr.rPr = f._rPr.get_or_add_rPr() if hasattr(f._rPr, 'rPr') else f._rPr
    ea = run._r.get_or_add_rPr().find(qn('a:ea'))
    if ea is None:
        ea = run._r.get_or_add_rPr().makeelement(qn('a:ea'), {})
        run._r.get_or_add_rPr().append(ea)
    ea.set('typeface', FONT)

def text(s, x, y, w, h, runs, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
         line_spacing=1.0, space_after=0):
    """runs: list of paragraphs; each paragraph = list of (txt, size, color, bold)"""
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, para in enumerate(runs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        if space_after: p.space_after = Pt(space_after)
        for (t, size, color, bold) in para:
            r = p.add_run(); r.text = t
            _set_font(r, size, color, bold)
    return tb

def box(s, x, y, w, h, fill=WHITE, line=LINE, radius=0.10, line_w=0.75, shadow=False):
    shp = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    try: shp.adjustments[0] = radius
    except Exception: pass
    shp.fill.solid(); shp.fill.fore_color.rgb = fill
    if line is None: shp.line.fill.background()
    else: shp.line.color.rgb = line; shp.line.width = Pt(line_w)
    shp.shadow.inherit = shadow
    return shp

def card_text(shp, paras, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, ml=0.14, mt=0.10, ls=1.0, sa=0, top=None):
    tf = shp.text_frame
    tf.word_wrap = True; tf.vertical_anchor = anchor
    tf.margin_left = Inches(ml); tf.margin_right = Inches(ml)
    tf.margin_top = Inches(mt if top is None else top); tf.margin_bottom = Inches(mt)
    for i, para in enumerate(paras):
        if i == 0:
            p = tf.paragraphs[0]
            for r in list(p.runs):  # 清掉旧 run，避免与已有内容合并
                r._r.getparent().remove(r._r)
        else:
            p = tf.add_paragraph()
        p.alignment = align; p.line_spacing = ls
        if sa: p.space_after = Pt(sa)
        for (t, size, color, bold) in para:
            r = p.add_run(); r.text = t
            _set_font(r, size, color, bold)
    return shp

def arrow(s, x1, y1, x2, y2, color=TEXT_MUTE, w=1.5, dash=None):
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color; c.line.width = Pt(w)
    if dash:
        d = c.line._get_or_add_ln()
        pd = d.makeelement(qn('a:prstDash'), {'val': dash}); d.append(pd)
    le = c.line._get_or_add_ln().makeelement(qn('a:tailEnd'), {'type': 'arrow', 'w': 'med', 'len': 'med'})
    c.line._get_or_add_ln().append(le)
    c.shadow.inherit = False
    return c

def header(s, num, title, subtitle=None):
    text(s, 0.6, 0.42, 11.0, 0.3, [[(f"{num:02d}", 14, PRIMARY, True)]])
    text(s, 0.6, 0.72, 12.1, 0.6, [[(title, 26, TEXT, True)]])
    if subtitle:
        text(s, 0.6, 1.32, 12.1, 0.35, [[(subtitle, 13, TEXT_SOFT, False)]])
    ln = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.6), Inches(1.24) if subtitle else Inches(1.32),
                            Inches(0.55), Inches(0.045))
    ln.fill.solid(); ln.fill.fore_color.rgb = PRIMARY; ln.line.fill.background(); ln.shadow.inherit = False

def chip(s, x, y, w, txt_, fill=PRIMARY_S, color=PRIMARY, size=11, h=0.34, bold=True):
    c = box(s, x, y, w, h, fill=fill, line=None, radius=0.5)
    card_text(c, [[(txt_, size, color, bold)]], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    return c

def bullets(shp, items, size=11.5, color=TEXT_SOFT, gap=3, ls=1.06, top=None):
    """向形状追加要点段落；若形状为空则复用默认段落。top 仅用于调整上边距。"""
    if top is not None:
        shp.text_frame.margin_top = Inches(top)
    paras = []
    for it in items:
        if isinstance(it, tuple):
            head, rest = it
            paras.append([("• ", size, PRIMARY, True), (head, size, TEXT, True), (rest, size, color, False)])
        else:
            paras.append([("• ", size, PRIMARY, True), (it, size, color, False)])
    tf = shp.text_frame
    empty = len(tf.paragraphs) == 1 and not tf.paragraphs[0].runs
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if (empty and i == 0) else tf.add_paragraph()
        p.line_spacing = ls; p.space_after = Pt(gap)
        for (t, size_, color_, bold_) in para:
            r = p.add_run(); r.text = t
            _set_font(r, size_, color_, bold_)

# =====================================================================
# S1 封面
# =====================================================================
s = slide(DARK)
# 装饰
box(s, 9.7, -1.2, 5.4, 5.4, fill=RGBColor(0x16, 0x22, 0x3C), line=None, radius=0.08)
box(s, 11.4, 4.6, 3.6, 3.6, fill=RGBColor(0x14, 0x1E, 0x36), line=None, radius=0.08)
text(s, 0.9, 1.15, 8.0, 0.4, [[("REAGENT · ARCHITECTURE", 13, RGBColor(0x6E,0x8C,0xC8), True)]])
text(s, 0.9, 1.7, 11.6, 1.9, [
    [("ReAgent × 手机 App 打通", 40, WHITE, True)],
    [("全过程架构设计原理", 40, WHITE, True)],
])
text(s, 0.9, 3.6, 11.6, 0.5, [[("从「只能局域网访问」到「每台设备一个子域名、443 直达」", 16, RGBColor(0x9F,0xB4,0xD8), False)]])
# 关键词 chips
kws = ["反向隧道 frp", "机器码身份", "泛域名证书", "控制面台账", "四层安全", "在线升级"]
x = 0.9
for k in kws:
    w = 0.55 + 0.155 * len(k)
    c = box(s, x, 4.35, w, 0.42, fill=RGBColor(0x1C, 0x2C, 0x4E), line=RGBColor(0x2E,0x44,0x74), radius=0.5)
    card_text(c, [[(k, 11, RGBColor(0xBF,0xD1,0xF0), False)]], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, ml=0.05)
    x += w + 0.18
text(s, 0.9, 6.55, 11.6, 0.4,
     [[("桌面客户端（Electron）· 云端网关（Nginx + frps + 控制面）· 手机 App 对接     |     2026-12", 11.5, RGBColor(0x6E,0x8C,0xC8), False)]])

# =====================================================================
# S2 背景与痛点
# =====================================================================
s = slide()
header(s, 1, "为什么要打通：局域网够不够？", "工作台很好用，但用户不在家的时候怎么办")
# 左：现状
c = box(s, 0.6, 1.9, 5.9, 4.9)
card_text(c, [[("现状", 15, TEXT, True)]], mt=0.16)
bullets(c, [
    ("工作台跑在 ", "127.0.0.1:8787，服务只监听本机回环"),
    ("手机 App 同一 WiFi 下 ", "可以用 https://192.168.x.x:8787 访问"),
    ("用户一出门 ", "（4G/5G、外地、跨网络）就完全连不上"),
    ("家用宽带普遍无公网 IP ", "（运营商 CGNAT），端口映射走不通"),
], size=12.5, gap=8)
# 右：三个诉求
c2 = box(s, 6.9, 1.9, 5.85, 4.9)
card_text(c2, [[("目标诉求", 15, TEXT, True)]], mt=0.16)
reqs = [("随时随地", "出门在外也能连回自己的电脑跑任务"),
        ("零配置", "用户不需要懂内网穿透、不需要开路由器"),
        ("可控可停", "每台设备可查、可停用，不能变成匿名后门")]
y = 2.6
for i, (t, d) in enumerate(reqs):
    cc = box(s, 7.2, y, 5.25, 1.18, fill=PRIMARY_S, line=None, radius=0.12)
    card_text(cc, [[(f"{i+1}  {t}", 13, PRIMARY_D, True)], [(d, 11, TEXT_SOFT, False)]],
              anchor=MSO_ANCHOR.MIDDLE, ml=0.2, ls=1.05)
    y += 1.36

# =====================================================================
# S3 设计原则总览
# =====================================================================
s = slide()
header(s, 2, "设计原则：五条主线", "整个方案的所有取舍，都能归结到这五点")
items = [
    ("反向连接", "用户电脑主动「连出」一根线到云网关，\n不要求公网 IP、不开任何入站端口"),
    ("机器码即身份", "一台电脑 = 一个机器码\n= 一个子域名 + 一条隧道\n+ 一份授权"),
    ("网关只转发", "云端不落地任何用户数据，\n只做 TLS 终止与按 Host 分发"),
    ("用户零感知", "安装即注册、断线自愈、地址变化\n自动跟随，全部封装在客户端"),
    ("纵深防御", "网络 / 传输 / 身份 / 数据四层，\n任何一层被绕过还有下一层"),
]
x = 0.6
for i, (t, d) in enumerate(items):
    w = 2.38
    c = box(s, x, 2.0, w, 3.3)
    box(s, x, 2.0, w, 0.12, fill=PRIMARY, line=None, radius=0)
    card_text(c, [[(f"0{i+1}", 20, PRIMARY, True)], [(t, 15, TEXT, True)], [(d, 10.5, TEXT_SOFT, False)]],
              mt=0.3, ml=0.18, ls=1.1, sa=4)
    x += w + 0.13
text(s, 0.6, 5.8, 12.1, 1.2, [
    [("一句话：", 14, TEXT, True), ("用户电脑主动连出一根线，云网关把它变成一个子域名；App 只需要「一个地址 + 一个长连接」。", 14, TEXT_SOFT, False)]
], line_spacing=1.2)

# =====================================================================
# S4 总体架构图
# =====================================================================
s = slide()
header(s, 3, "总体架构：三层 + 一条隧道", "手机 App → 云端网关 → 用户电脑，全链路 HTTPS")

# 手机 App
c = box(s, 0.6, 2.05, 2.7, 1.7, fill=PRIMARY, line=None, radius=0.12)
card_text(c, [[("手机 App", 15, WHITE, True)], [("Android / iOS", 10.5, RGBColor(0xD5,0xE2,0xFF), False)],
              [("扫码或查询得到地址", 9.5, RGBColor(0xBF,0xD1,0xF0), False)]],
          align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, ls=1.05)
# 云网关大框
c = box(s, 4.4, 1.85, 4.5, 4.6, fill=WHITE, line=LINE, radius=0.06)
card_text(c, [[("云端网关 · 一台 2C 云主机（Ubuntu 24.04 / 894MB）", 11.5, TEXT, True)]], mt=0.12, ml=0.16)
c = box(s, 4.65, 2.45, 4.0, 1.05, fill=PRIMARY_S, line=None, radius=0.1)
card_text(c, [[("Nginx :443", 12, PRIMARY_D, True)],
              [("按 Host 分发 → u<端口>.reagent.ominibits.cn", 9.5, TEXT_SOFT, False)]],
          anchor=MSO_ANCHOR.MIDDLE, ml=0.16, ls=1.05)
c = box(s, 4.65, 3.65, 4.0, 1.05, fill=PRIMARY_S, line=None, radius=0.1)
card_text(c, [[("frps 隧道服务端 :7000（TLS）", 12, PRIMARY_D, True)],
              [("allowPorts 白名单：仅允许映射到 127.0.0.1:30000-30099", 9.5, TEXT_SOFT, False)]],
          anchor=MSO_ANCHOR.MIDDLE, ml=0.16, ls=1.05)
c = box(s, 4.65, 4.85, 4.0, 1.35, fill=PRIMARY_S, line=None, radius=0.1)
card_text(c, [[("控制面 control.py :8099", 12, PRIMARY_D, True)],
              [("Python + SQLite 台账：机器码 ↔ 端口 ↔ token", 9.5, TEXT_SOFT, False)],
              [("register / heartbeat / status / disable", 9.5, TEXT_MUTE, False)]],
          anchor=MSO_ANCHOR.MIDDLE, ml=0.16, ls=1.05)
# 用户电脑
c = box(s, 10.0, 1.85, 2.75, 4.6, fill=WHITE, line=LINE, radius=0.06)
card_text(c, [[("用户电脑（Windows）", 12.5, TEXT, True)]], mt=0.12, ml=0.16)
c = box(s, 10.25, 2.5, 2.25, 1.0, fill=GREEN_S, line=None, radius=0.1)
card_text(c, [[("ReAgent 客户端", 11.5, GREEN, True)], [("Electron + 托盘守护", 9, TEXT_SOFT, False)]],
          anchor=MSO_ANCHOR.MIDDLE, ml=0.14, ls=1.05)
c = box(s, 10.25, 3.7, 2.25, 1.0, fill=AMBER_S, line=None, radius=0.1)
card_text(c, [[("frpc.exe", 11.5, AMBER, True)], [("tunnel.mjs 守护/自愈", 9, TEXT_SOFT, False)]],
          anchor=MSO_ANCHOR.MIDDLE, ml=0.14, ls=1.05)
c = box(s, 10.25, 4.9, 2.25, 1.0, fill=GREEN_S, line=None, radius=0.1)
card_text(c, [[("工作台服务", 11.5, GREEN, True)], [("127.0.0.1:8787", 9, TEXT_SOFT, False)]],
          anchor=MSO_ANCHOR.MIDDLE, ml=0.14, ls=1.05)
# 箭头
arrow(s, 3.3, 2.9, 4.4, 2.9, PRIMARY, 2.2)
text(s, 3.05, 2.42, 1.6, 0.3, [[("HTTPS / WSS", 10, PRIMARY, True)]], align=PP_ALIGN.CENTER)
arrow(s, 10.0, 4.2, 8.9, 4.2, AMBER, 2.2)
text(s, 8.95, 3.75, 1.6, 0.5, [[("隧道主动连出", 10, AMBER, True)], [(":7000 · TLS", 9, TEXT_MUTE, False)]], align=PP_ALIGN.CENTER)
arrow(s, 8.45, 6.05, 10.0, 5.7, TEXT_MUTE, 1.2, dash='dash')
text(s, 8.35, 6.2, 2.2, 0.3, [[("注册 / 心跳 :8099", 9, TEXT_MUTE, False)]], align=PP_ALIGN.CENTER)
text(s, 0.6, 6.75, 12.1, 0.5, [
    [("关键：", 12, PRIMARY, True),
     ("用户侧不开放任何入站端口 —— 隧道由 frpc 主动向网关发起；App 侧只需访问标准 443。", 12, TEXT_SOFT, False)]
])

# =====================================================================
# S5 一次请求的全流程
# =====================================================================
s = slide()
header(s, 4, "一次请求的全流程", "从 App 点「发送」到消息出现在家里电脑的屏幕上")
steps = [
    ("① 建立隧道（先于请求）", "frpc 启动 → 连上网关 :7000（TLS）→ 申请把本地 8787 映射到网关 30000-30099 的某个端口", AMBER),
    ("② App 发起请求", "HTTPS 访问 https://u<端口>.reagent.ominibits.cn/（或旧版 https://…:200xx/）", PRIMARY),
    ("③ Nginx 按 Host 分发", "泛域名证书终止 TLS → 依子域名反代到 127.0.0.1:<映射端口>", PRIMARY),
    ("④ frps 走隧道回传", "把请求从网关内部送到对应 frpc 的连接上（不经过公网）", AMBER),
    ("⑤ 本机工作台处理", "frpc 转给 127.0.0.1:8787，与局域网访问完全一致的接口", GREEN),
    ("⑥ 流式返回", "响应原路返回；WebSocket 长连接 wss://…/ws 同一端口，断线指数退避重连", GREEN),
]
y = 1.85
for i, (t, d, col) in enumerate(steps):
    c = box(s, 0.6, y, 12.15, 0.72, fill=WHITE, line=LINE, radius=0.14)
    chip(s, 0.85, y + 0.19, 0.16, "", fill=col)
    text(s, 1.2, y + 0.10, 3.6, 0.5, [[(t, 12.5, TEXT, True)]], anchor=MSO_ANCHOR.MIDDLE)
    text(s, 4.9, y + 0.10, 7.6, 0.55, [[(d, 11, TEXT_SOFT, False)]], anchor=MSO_ANCHOR.MIDDLE)
    if i < len(steps) - 1:
        arrow(s, 0.93, y + 0.72, 0.93, y + 0.83, TEXT_MUTE, 1.2)
    y += 0.83
text(s, 0.6, 6.95, 12.1, 0.4, [
    [("首包注意：", 11.5, RED, True), ("隧道首次连通约 1~3 秒，App 首包超时建议 ≥ 10 秒。", 11.5, TEXT_SOFT, False)]
])

# =====================================================================
# S6 决策一：为什么是反向隧道 + frp
# =====================================================================
s = slide()
header(s, 5, "核心决策 ①：反向隧道，而不是公网 IP / 端口映射", "家用宽带的现实决定了方向")
rows = [
    ("备选 A：给用户分公网 IP", "云厂商公网 IP 贵、按台计费，用户规模一大成本线性涨；且用户电脑仍在 NAT 后面"),
    ("备选 B：路由器端口映射", "要求用户有公网 IP + 懂路由器，CGNAT 下根本做不到；「零配置」直接破产"),
    ("最终：反向隧道（frpc 主动连出）", "NAT 后面也能通（连出方向永远放行）；用户零配置；对外只暴露 443；网关停机不影响用户本机"),
]
y = 1.9
for i, (t, d) in enumerate(rows):
    last = i == 2
    c = box(s, 0.6, y, 12.15, 1.28, fill=GREEN_S if last else WHITE, line=GREEN if last else LINE,
            line_w=1.2 if last else 0.75, radius=0.1)
    card_text(c, [[(t, 13.5, GREEN if last else TEXT, True)], [(d, 11.5, TEXT_SOFT, False)]],
              anchor=MSO_ANCHOR.MIDDLE, ml=0.24, ls=1.08)
    y += 1.46
# 为什么 frp
c = box(s, 0.6, 6.35, 12.15, 0.85, fill=PRIMARY_S, line=None, radius=0.12)
card_text(c, [
    [("为什么选 frp（现成轮子）：", 12, PRIMARY_D, True),
     ("成熟的 frps/frpc、TLS 接入、token 鉴权、端口白名单都自带；自研 WebSocket 隧道被留作长期备选。MVP 用「全局 token + enroll 口令 + 端口白名单」兜底，后续可升级为一机一凭据。", 11.5, TEXT_SOFT, False)]
], anchor=MSO_ANCHOR.MIDDLE, ml=0.24, ls=1.1)

# =====================================================================
# S7 决策二：机器码即身份
# =====================================================================
s = slide()
header(s, 6, "核心决策 ②：机器码是唯一身份", "注册即分配、心跳即在线、停用即下线")
# 左：分配规则链
c = box(s, 0.6, 1.95, 6.0, 4.4)
card_text(c, [[("地址分配规则", 14, TEXT, True)]], mt=0.16, ml=0.2)
chain = [
    ("机器码", "sha512(MachineGuid + 数据盘序列号) → 128 位十六进制", AMBER),
    ("注册", "tunnel.mjs --ensure → POST /api/tunnel/register（带 enroll 口令）", PRIMARY),
    ("分配", "控制面分一个公网端口 + 后端端口 30000-30099 + 24 位 token", PRIMARY),
    ("绑定", "子域名 u<端口>.reagent.ominibits.cn ↔ nginx conf 自动生成并 reload", GREEN),
]
y = 2.5
for t, d, col in chain:
    cc = box(s, 0.9, y, 5.4, 0.85, fill=BG, line=LINE, radius=0.12)
    card_text(cc, [[(t + "  ", 12, col, True), (d, 10.5, TEXT_SOFT, False)]],
              anchor=MSO_ANCHOR.MIDDLE, ml=0.16, ls=1.05)
    if t != "绑定":
        arrow(s, 3.6, y + 0.85, 3.6, y + 0.98, TEXT_MUTE, 1.2)
    y += 0.98
# 右：生命周期
c = box(s, 6.9, 1.95, 5.85, 4.4)
card_text(c, [[("台账与生命周期", 14, TEXT, True)]], mt=0.16, ml=0.2)
bullets(c, [
    ("台账：", "SQLite 记录机器码 ↔ 端口 ↔ token ↔ 启用状态"),
    ("心跳：", "客户端 60 秒一次 → 控制面据此判断在线/离线"),
    ("在线状态：", "App 轮询 GET /api/tunnel/status?machineCode=…（建议 30~60s）"),
    ("停用：", "管理接口一键 disable → 自动移除 nginx 配置 → 公网立即 404"),
    ("自愈：", "客户端每次启动都向网关要最新配置，host/端口/token 变了自动重写 frpc.toml 并重启"),
], size=11.5, gap=7)
text(s, 0.6, 6.6, 12.1, 0.6, [
    [("好处：", 12, PRIMARY, True),
     ("身份、寻址、授权、运维四件事共用同一个机器码，不需要另建一套账号体系。", 12, TEXT_SOFT, False)]
])

# =====================================================================
# S8 决策三：客户端自动化（tunnel.mjs 五步 + 自愈）
# =====================================================================
s = slide()
header(s, 7, "核心决策 ③：把复杂性封装进客户端", "用户「装了个软件」，其余全部自动发生")
steps8 = [
    ("1 读机器码", "license.lic 的 code 字段"),
    ("2 注册", "POST /register → url/端口/token"),
    ("3 自检 frpc", "缺失/被杀软改动 → 自动从网关重新下载 + SHA256 校验"),
    ("4 生成并拉起", "写 frpc.toml → 先 taskkill 旧 frpc（防撞名 502）→ 启动"),
    ("5 守护", "常驻 60s 心跳；掉线自动重拉；结果写 gateway.json"),
]
x = 0.6
for t, d in steps8:
    w = 2.32
    c = box(s, x, 1.95, w, 2.6)
    box(s, x, 1.95, w, 0.1, fill=PRIMARY, line=None, radius=0)
    card_text(c, [[(t, 13, PRIMARY_D, True)], [(d, 10.5, TEXT_SOFT, False)]], mt=0.28, ml=0.16, ls=1.1)
    if x < 10:
        arrow(s, x + w + 0.01, 3.2, x + w + 0.12, 3.2, TEXT_MUTE, 1.5)
    x += w + 0.14
# 自愈细节
c = box(s, 0.6, 4.85, 12.15, 1.75, fill=WHITE, line=LINE, radius=0.08)
card_text(c, [[("自愈能力（真机踩坑换来的）", 13, TEXT, True)]], mt=0.14, ml=0.2)
bullets(c, [
    ("frpc.exe 被 360/火绒隔离删除", " → 自动从网关重新下载，SHA256 不符也重下；托盘提供「修复隧道」"),
    ("同一台机器起多个 frpc 会撞 proxy 名", " → 间歇性 502；启动前先 taskkill 保证单实例"),
    ("网关地址/证书换了", " → 每次 --ensure 都拉最新配置，自动重写 frpc.toml，客户端无需重装"),
], size=11.5, gap=5, top=0.5)

# =====================================================================
# S9 决策四：证书演进三代
# =====================================================================
s = slide()
header(s, 8, "核心决策 ④：域名与证书的三代演进", "每一代都在解决上一代被用户/系统投诉的问题")
gens = [
    ("第一代 · v0.10.0", "IP + 端口 + 自签证书", "https://39.107.204.56:2000x/",
     ["能跑，但浏览器/App 全报警", "App 被迫做证书 pinning", "地址难记难传"]),
    ("第二代 · v0.10.2", "域名 + Let's Encrypt 正式证书", "https://reagent.ominibits.cn:200xx/",
     ["RSA + ISRG Root X1（兼容 Schannel）", "系统信任链校验 → App 免 pinning", "仍要处理非 443 端口"]),
    ("第三代 · v0.10.3+", "泛域名 + 按 Host 分发（443）", "https://u<端口>.reagent.ominibits.cn/",
     ["*.reagent.ominibits.cn 泛域名证书", "标准 443，任何网络环境都通", "新增用户自动写 nginx 配置 + reload"]),
]
x = 0.6
for i, (ver, t, addr, pts) in enumerate(gens):
    last = i == 2
    c = box(s, x, 1.95, 3.95, 4.35, fill=WHITE if not last else PRIMARY_S,
            line=PRIMARY if last else LINE, line_w=1.2 if last else 0.75, radius=0.08)
    card_text(c, [
        [(ver, 11, PRIMARY if last else TEXT_MUTE, True)],
        [(t, 13.5, TEXT, True)],
        [(addr, 9.5, PRIMARY_D if last else TEXT_SOFT, False)],
    ], mt=0.16, ml=0.18, ls=1.05, sa=2)
    bullets(c, pts, size=10.5, gap=4)
    if i < 2:
        arrow(s, x + 3.97, 4.0, x + 4.13, 4.0, TEXT_MUTE, 1.8)
    x += 4.11
text(s, 0.6, 6.55, 12.1, 0.7, [
    [("证书续期全自动：", 12, TEXT, True),
     ("DNS-01 验证（阿里云 RAM 子账号）+ certbot 续期钩子 → 自动重启控制面重写全部用户配置并 reload nginx，全程无人值守。", 11.5, TEXT_SOFT, False)]
], line_spacing=1.15)

# =====================================================================
# S10 安全：四层纵深
# =====================================================================
s = slide()
header(s, 9, "安全设计：四层纵深防御", "每一层独立生效，任何一层被绕过还有下一层")
layers = [
    ("网络层", PRIMARY, ["443 只暴露网关；7000 仅隧道接入", "安全组收紧到 22/443/7000", "未知子域名 → 443 default 404", "frps allowPorts 白名单：只能映射到 127.0.0.1:30000-30099"]),
    ("传输层", GREEN, ["泛域名正式证书（系统信任链，免 pinning）", "WebSocket 与 HTTPS 走同一 TLS", "frpc ↔ frps 之间强制 TLS + token", "大文件上限 1024MB，超限直接拒绝"]),
    ("身份层", AMBER, ["机器码 = sha512(主板 GUID + 磁盘序列号)，重装/换盘即变", "enroll 共享口令挡住随手扫描注册", "24 位一次性 token 才能拉配置/建隧道", "Ed25519 授权文件独立控权，本机留痕"]),
    ("数据层", RED, ["网关只转发、不落地任何用户数据", "台账只存机器码/端口/token 映射", "仓库不含私钥、AccessKey、网关凭据", "管理接口独立 ADMIN_KEY，可一键停用某台机器"]),
]
x = 0.6
for t, col, pts in layers:
    w = 2.95
    c = box(s, x, 1.95, w, 4.6)
    box(s, x, 1.95, w, 0.55, fill=col, line=None, radius=0.0)
    hdr = box(s, x, 1.95, w, 0.55, fill=col, line=None, radius=0.0)
    card_text(hdr, [[(t, 14, WHITE, True)]], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    bullets(c, pts, size=10.5, gap=6, top=0.72)
    x += w + 0.115
text(s, 0.6, 6.75, 12.1, 0.4, [
    [("待加强：", 11.5, RED, True), ("注册接口限流、授权状态联动校验（失效直接 403）、扫码一次性 token —— 已列入 P1/P2 路线。", 11.5, TEXT_SOFT, False)]
])

# =====================================================================
# S11 App 侧对接要点
# =====================================================================
s = slide()
header(s, 10, "手机 App 侧对接要点", "App 只需要「一个地址 + 一个长连接」，其余复杂性都在两端消化")
pairs = [
    ("地址从哪来", "三选一，建议都支持：① 扫码（接口返回的公网地址排第一）② 托盘菜单一键复制 ③ GET /api/tunnel/status?machineCode=… 查询"),
    ("不要把地址写死", "重新注册可能换端口；以扫码/查询结果为准，本地保存后启动时校验"),
    ("证书", "泛域名正式证书 → OkHttp/NSURLSession 默认信任链即可，无需 pinning；想加固可对域名做指纹固定"),
    ("长连接", "wss://<地址>/ws 与 HTTPS 同端口同证书；断线自动重连（指数退避）"),
    ("局域网优先", "同一 WiFi 下先试 https://192.168.x.x:8787/（更快），2 秒失败自动切公网；切地址要迁移登录态"),
    ("大文件", "单文件上限 1024MB；网关已放行，App 建议分片上传 + 断点续传 + 进度"),
]
y = 1.9
for t, d in pairs:
    c = box(s, 0.6, y, 12.15, 0.72, fill=WHITE, line=LINE, radius=0.12)
    text(s, 0.85, y + 0.08, 2.6, 0.56, [[(t, 12, PRIMARY, True)]], anchor=MSO_ANCHOR.MIDDLE)
    text(s, 3.6, y + 0.08, 8.9, 0.56, [[(d, 10.8, TEXT_SOFT, False)]], anchor=MSO_ANCHOR.MIDDLE, )
    y += 0.815
# App 功能路线
text(s, 0.6, 6.85, 12.1, 0.5, [
    [("App 功能路线：", 11.5, TEXT, True),
     ("P0 设备列表/地址切换/重连提示  →  P1 扫码绑定/推送通知/文件传输/多设备  →  P2 换端口自助/授权同步/状态推送", 11, TEXT_SOFT, False)]
])

# =====================================================================
# S12 版本演进时间线
# =====================================================================
s = slide()
header(s, 11, "全过程版本演进", "不是一次设计出来的，是十个版本迭代出来的")
tl = [
    ("v0.8.0", "桌面客户端", "Electron 独立窗口/托盘/开机自启"),
    ("v0.9.x", "运行时升级", "内置 Node/JRE/Python/Git 打包"),
    ("v0.10.0", "公网打通 MVP", "frp 隧道 + 网关 + 扫码公网地址"),
    ("v0.10.1", "隧道健壮性", "frpc 缺失自动下载 + 校验"),
    ("v0.10.2", "域名+正式证书", "LE 证书，免 pinning，自动跟随网关变更"),
    ("v0.10.3", "泛域名 443", "按 Host 分发，告别非标端口"),
    ("v0.11.0", "在线升级", "Ed25519 签名清单 + 后台静默更新"),
    ("v0.11.1", "打磨发布", "修复与稳定性收尾"),
]
# 时间轴
arrow(s, 0.7, 4.1, 12.6, 4.1, LINE, 2.5)
x = 1.2
n = len(tl)
gap = (11.9 - 1.2) / (n - 1)
for i, (ver, t, d) in enumerate(tl):
    cx = x + i * gap
    on = i >= 2
    dot = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(cx - 0.09), Inches(4.01), Inches(0.2), Inches(0.2))
    dot.fill.solid(); dot.fill.fore_color.rgb = PRIMARY if on else RGBColor(0xC5, 0xCE, 0xDC)
    dot.line.color.rgb = WHITE; dot.line.width = Pt(1.5); dot.shadow.inherit = False
    up = i % 2 == 0
    ty = 2.0 if up else 4.55
    c = box(s, cx - 0.72, ty, 1.6, 1.55, fill=WHITE, line=PRIMARY if on else LINE,
            line_w=1.1 if on else 0.75, radius=0.1)
    card_text(c, [[(ver, 11, PRIMARY if on else TEXT_MUTE, True)], [(t, 11.5, TEXT, True)],
                  [(d, 8.5, TEXT_SOFT, False)]], align=PP_ALIGN.CENTER, mt=0.08, ml=0.08, ls=1.0, sa=1)
    ln = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(cx), Inches(4.11), Inches(cx),
                                Inches(3.55) if up else Inches(4.55))
    ln.line.color.rgb = LINE; ln.line.width = Pt(1); ln.shadow.inherit = False
text(s, 0.6, 6.55, 12.1, 0.6, [
    [("经验：", 12, PRIMARY, True),
     ("先打通（能连上）→ 再正规（正式证书）→ 再标准（443）→ 再闭环（在线升级）。每一步都对应一个真实用户的抱怨。", 12, TEXT_SOFT, False)]
])

# =====================================================================
# S13 踩坑实录
# =====================================================================
s = slide()
header(s, 12, "踩坑实录：真机踩出来的每一条", "问题 → 根因 → 修复")
pits = [
    ("二维码能扫，手机却 502", "隧道程序 frpc.exe 被 360/火绒静默隔离删除",
     "缺失/校验不符自动从网关重新下载（SHA256）；托盘加「修复隧道」"),
    ("「会话连接已断开」反复弹", "Electron 的 certificate-error 处理不覆盖 WebSocket 的 TLS 校验",
     "换 Let's Encrypt 正式证书后从根上消失；App 侧做指数退避重连"),
    ("间歇性 502 / 时通时断", "同一台机器起了多个 frpc，proxy 名冲突",
     "启动前先 taskkill 全部 frpc，保证单实例"),
    ("Windows 自带 curl 连不通", "Schannel 对默认链握手失败（浏览器/Android 正常）",
     "证书坚持 RSA + ISRG Root X1；排障用浏览器或 openssl，别用 Windows curl"),
    ("证书续期后用户全挂", "80 端口未放行，HTTP-01 验证失败",
     "改 DNS-01（阿里云 RAM 子账号），与端口放行解耦；续期钩子自动 reload"),
]
y = 1.9
for t, cause, fix in pits:
    c = box(s, 0.6, y, 12.15, 0.92, fill=WHITE, line=LINE, radius=0.1)
    text(s, 0.85, y + 0.10, 3.1, 0.72, [[(t, 11.5, RED, True)]], anchor=MSO_ANCHOR.MIDDLE)
    text(s, 4.1, y + 0.08, 4.3, 0.78, [[("根因  ", 9.5, TEXT_MUTE, True), (cause, 10, TEXT_SOFT, False)]],
         anchor=MSO_ANCHOR.MIDDLE, )
    text(s, 8.6, y + 0.08, 4.0, 0.78, [[("修复  ", 9.5, GREEN, True), (fix, 10, TEXT_SOFT, False)]],
         anchor=MSO_ANCHOR.MIDDLE)
    y += 1.0

# =====================================================================
# S14 容量与运维
# =====================================================================
s = slide()
header(s, 13, "容量与运维：一台 2C 小主机撑住全部", "nginx + frps + 控制面各只占 10~30MB 内存")
c = box(s, 0.6, 1.95, 5.9, 4.5)
card_text(c, [[("容量估算", 14, TEXT, True)]], mt=0.16, ml=0.2)
bullets(c, [
    ("内存：", "894MB 云主机绰绰有余，组件都是轻量级"),
    ("CPU：", "纯转发场景几乎不耗"),
    ("真正瓶颈是带宽：", "所有上传/下载都过网关，建议 5~10Mbps 起步，按并发×峰值预估"),
    ("扩容：", "改 RGTG_PUBLIC_PORT_END 扩端口段，同步更新安全组与 frps allowPorts"),
], size=11.5, gap=7)
c = box(s, 6.9, 1.95, 5.85, 4.5)
card_text(c, [[("日常运维", 14, TEXT, True)]], mt=0.16, ml=0.2)
bullets(c, [
    ("systemd 三件套：", "rgtg-frps / rgtg-control / nginx，开机自启、崩溃自动拉起"),
    ("台账查询：", "admin 接口列出全部机器码↔端口↔状态"),
    ("一键停用：", "disable 某台机器 → nginx 配置自动移除"),
    ("排障三板斧：", "systemctl status / tail frps.log / 用浏览器（别用 Windows curl）测 /api/healthz"),
], size=11.5, gap=7)

# =====================================================================
# S15 下一步演进
# =====================================================================
s = slide()
header(s, 14, "下一步演进路线", "从「能用」到「好用」再到「省心」")
cols = [
    ("P0 · 稳定性", GREEN, [
        "隧道客户端逐步改 Node 实现，摆脱被杀软误杀的 exe",
        "注册接口加限流 + 来源校验",
        "frpc 进程级监控与更激进的自愈",
    ]),
    ("P1 · 体验", PRIMARY, [
        "扫码绑定 + 设备重命名/备注",
        "任务完成/失败推送通知",
        "分片上传 + 断点续传 + 后台传输",
        "一台手机管理多台 ReAgent",
    ]),
    ("P2 · 服务端能力", PURPLE, [
        "设备自助换端口 / 重置隧道 token",
        "授权状态联动：失效直接 403",
        "扫码一次性 token 换 session",
        "网关 WebSocket 推送设备上下线",
    ]),
]
x = 0.6
for t, col, pts in cols:
    w = 3.95
    c = box(s, x, 1.95, w, 4.3)
    box(s, x, 1.95, w, 0.5, fill=col, line=None, radius=0.0)
    hdr = box(s, x, 1.95, w, 0.5, fill=col, line=None, radius=0.0)
    card_text(hdr, [[(t, 13, WHITE, True)]], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    bullets(c, pts, size=11, gap=7, top=0.68)
    x += w + 0.15
text(s, 0.6, 6.5, 12.1, 0.6, [
    [("架构上留的口子：", 12, TEXT, True),
     ("全局 token 可平滑升级为一机一凭据（frps 插件或自研隧道）；控制面已是独立服务，加接口不影响客户端。", 12, TEXT_SOFT, False)]
])

# =====================================================================
# S16 总结
# =====================================================================
s = slide(DARK)
text(s, 0.9, 1.0, 11.5, 0.4, [[("全过程一句话", 13, RGBColor(0x6E,0x8C,0xC8), True)]])
text(s, 0.9, 1.5, 11.6, 1.3, [
    [("「用户电脑主动连出一根线，", 30, WHITE, True)],
    [("云网关把它变成一个子域名。」", 30, WHITE, True)],
])
summ = [
    ("客户端", "把复杂性全部封装：隧道自愈、证书正规、授权留痕、在线升级一键完成"),
    ("服务端", "只转发不落地、每台设备一个身份、随时可查可停"),
    ("App 侧", "只需要「一个地址 + 一个长连接」，其余全部在两端消化"),
]
y = 3.4
for t, d in summ:
    c = box(s, 0.9, y, 11.5, 0.85, fill=RGBColor(0x1A, 0x27, 0x44), line=RGBColor(0x2A, 0x3C, 0x64), radius=0.12)
    text(s, 1.2, y + 0.12, 1.7, 0.6, [[(t, 13, RGBColor(0x7E,0xA6,0xF5), True)]], anchor=MSO_ANCHOR.MIDDLE)
    text(s, 3.0, y + 0.12, 9.2, 0.6, [[(d, 12.5, RGBColor(0xC9,0xD6,0xEE), False)]], anchor=MSO_ANCHOR.MIDDLE)
    y += 1.0
text(s, 0.9, 6.7, 11.5, 0.4, [[("ReAgent · 2026-12 · 依据 v0.8.0 → v0.11.1 真实版本记录与代码实现整理", 11, RGBColor(0x6E,0x8C,0xC8), False)]])

out = r"D:/code/48reagent-for-window/release/ReAgent-手机App打通-架构设计原理.pptx"
prs.save(out)
print("saved:", out, "slides:", len(prs.slides._sldIdLst))