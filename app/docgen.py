# -*- coding: utf-8 -*-
"""用户版使用说明 PDF 生成：两页纸回答三个问题（是什么/解决什么/怎么用）"""
from __future__ import annotations

import fitz

ACCENT = (0.208, 0.455, 0.941)      # #3574f0
DARK = (0.13, 0.15, 0.18)
GRAY = (0.45, 0.48, 0.52)
LIGHT = (0.93, 0.95, 0.97)
WHITE = (1, 1, 1)
W, H = 595, 842
CN = "china-s"


def _tb(page, rect, text, size, color, align=0, lh=1.4):
    """insert_textbox：高度差一点点时自动扩 4pt 重试；仍放不下则报错（不许静默截断）"""
    left = page.insert_textbox(rect, text, fontname=CN, fontsize=size,
                               color=color, align=align, lineheight=lh)
    if left < 0:
        rect = fitz.Rect(rect.x0, rect.y0, rect.x1, rect.y1 + 4)
        left = page.insert_textbox(rect, text, fontname=CN, fontsize=size,
                                   color=color, align=align, lineheight=lh)
    assert left >= 0, f"文本溢出 {left:.1f}pt: {text[:20]}..."
    return left


def _section_title(p, y, num, title):
    p.draw_circle(fitz.Point(52, y + 11), 12, color=None, fill=ACCENT)
    _tb(p, fitz.Rect(40, y + 1, 64, y + 24), num, 12, WHITE, align=1)
    _tb(p, fitz.Rect(74, y + 1, W - 40, y + 24), title, 15, DARK)
    return y + 36


def _bullets(p, y, rows, x=44, size=10.5, gap=21):
    """rows: [(短语, 说明)]"""
    for head, desc in rows:
        p.draw_rect(fitz.Rect(x, y + 5, x + 6, y + 11), color=None, fill=ACCENT)
        _tb(p, fitz.Rect(x + 14, y, W - 40, y + 16), head, size, DARK)
        if desc:
            head_w = len(head) * size
            _tb(p, fitz.Rect(x + 14 + head_w, y, W - 40, y + 16), " " + desc, size, GRAY)
        y += gap
    return y


def _footer(p, page_no, version):
    p.draw_line(fitz.Point(40, H - 44), fitz.Point(W - 40, H - 44),
                color=(0.85, 0.87, 0.9), width=0.8)
    _tb(p, fitz.Rect(40, H - 40, W - 40, H - 10),
        f"作者：白马河 · 562163514@qq.com · 陕西西咸新区磐远数智科技事务所"
        f"　|　v{version} · 本地运行 · 不上传数据　|　{page_no}/2", 8.5, GRAY)


def generate_user_manual(path: str, version: str = "1.0") -> str:
    doc = fitz.open()

    # ---------- 第 1 页：是什么 / 解决什么 ----------
    p = doc.new_page(width=W, height=H)
    p.draw_rect(fitz.Rect(0, 0, W, 92), color=None, fill=ACCENT)
    _tb(p, fitz.Rect(40, 16, W - 40, 60), "磐远发票批量打印助手", 23, WHITE)
    _tb(p, fitz.Rect(40, 58, W - 40, 80), "使用说明（用户版）· 三个问题看懂这个软件", 11, (0.88, 0.93, 1))

    y = 114
    y = _section_title(p, y, "1", "这是个什么软件？")
    p.draw_rect(fitz.Rect(40, y, W - 40, y + 82), radius=0.03, color=None, fill=LIGHT)
    _tb(p, fitz.Rect(54, y + 8, W - 54, y + 78),
        "一款给经常出差的人用的 Windows 小工具：把一堆发票（PDF / OFD / 图片 / 压缩包）"
        "丢进文件夹，它自动识别分类、生成报销台账、批量打印发票。"
        "全程在你自己的电脑上处理——不注册、不上传发票；只有检查更新和邮箱收取"
        "两处联网，均可关闭。",
        11, DARK, lh=1.5)
    y += 100

    y = _section_title(p, y, "2", "能帮你解决什么问题？")
    y = _bullets(p, y, [
        ("发票乱：", "PDF、OFD、图片、压缩包统统自动识别，按出差分段整理"),
        ("改名烦：", "自动按「日期-金额-类型」重命名，如 20260608-990元-飞机-电子行程单"),
        ("记账慢：", "一键生成 Excel 报销台账，和手工台账同格式，直接交财务"),
        ("打印累：", "一键按顺序打印：A4 纸、实际大小，横版竖版自动选对"),
        ("怕漏票：", "「发票齐全检查」：交通闭环/住宿天数，以及报销单金额与明细逐段核对"),
        ("连不上打印机：", "自动扫描局域网共享打印机，双击连接；打印服务没开，按你的系统一步步教"),
        ("电脑啥都没装：", "ZIP / 7Z / RAR 直接解压，无广告无弹窗，解压软件都不用装"),
    ], size=10.5, gap=23)

    # 中部留白区放一张“三步”示意条
    y += 8
    p.draw_rect(fitz.Rect(40, y, W - 40, y + 52), radius=0.06, color=None, fill=(0.96, 0.97, 0.99))
    flow = ["① 添加", "② 核对", "③ 台账", "④ 打印"]
    bw = (W - 80) / 4
    for i, s in enumerate(flow):
        pad = 10 if i else 2
        _tb(p, fitz.Rect(40 + bw * i + pad, y + 18, 40 + bw * (i + 1) - 10, y + 40),
            s, 11.5, ACCENT, align=1)
    _footer(p, 1, version)

    # ---------- 第 2 页：怎么用 ----------
    p = doc.new_page(width=W, height=H)
    y = 56
    y = _section_title(p, y, "3", "怎么用？三步搞定")
    steps = [
        ("添加", "点「➕ 添加文件夹」，选中放发票的文件夹，等进度条走完（首次约一两分钟）"),
        ("核对", "左边列表按出差分组，点任何一张可在右边预览；识别不对的直接改，你的修改"
                 "永远不会被覆盖；中途补了新发票，再点一次扫描即可"),
        ("出活", "「一键命名」直接把源文件改好名 →「生成台账」→「一键打印」或「导出合并PDF」，交财务"),
    ]
    for i, (head, desc) in enumerate(steps, start=1):
        p.draw_rect(fitz.Rect(40, y, W - 40, y + 76), radius=0.04,
                    color=(0.88, 0.9, 0.94), fill=LIGHT)
        p.draw_rect(fitz.Rect(40, y, 92, y + 76), radius=0.04, color=None, fill=ACCENT)
        _tb(p, fitz.Rect(40, y + 18, 92, y + 62), str(i), 26, WHITE, align=1)
        _tb(p, fitz.Rect(104, y + 10, W - 52, y + 30), head, 13, ACCENT)
        _tb(p, fitz.Rect(104, y + 32, W - 52, y + 70), desc, 10.5, DARK, lh=1.4)
        y += 90

    y += 4
    _tb(p, fitz.Rect(40, y, W - 40, y + 22), "小提示", 13, DARK)
    y += 26
    y = _bullets(p, y, [
        ("放心改：", "原始发票一个都不会动，整理结果放在独立的「报销整理输出」文件夹"),
        ("只想打印：", "「一键打印」旁小箭头 →「直接打印文件 / 文件夹」，不用先整理"),
        ("打印机没反应：", "「打印机设置」里一键启用服务，或看图文指引（按系统给步骤）"),
        ("没打印机：", "一键打印旁箭头→导出选中差旅的 PDF，每段一份发人代打"),
        ("找作者：", "「关于」里有作者邮箱——想改什么、想加什么，欢迎联系"),
    ], size=10.5, gap=22)
    _footer(p, 2, version)

    doc.save(path, garbage=4, deflate=True)
    doc.close()
    return path
