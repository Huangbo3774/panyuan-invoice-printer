# -*- coding: utf-8 -*-
"""导出合并 PDF：按列表顺序把票据拼成 A4 打印文件。

每张票据 = 一张 A4 页面：横版票据用 A4 横向、竖版用纵向，票面按实际大小居中；
票面大于 A4 时等比缩小。把这份 PDF 发给别人，用任何 PDF 阅读器选「实际大小」
打印即可得到与软件直接打印完全一致的效果。

特殊处理：带 /Rotate 旋转属性的页面（如高速票行程单 MediaBox 竖排+旋转90），
show_pdf_page 不会应用页面旋转（会侧倒并被裁切）——这类页先按显示方向高 DPI
渲染成位图再嵌入，保证方向正确、完整不截断。
"""
from __future__ import annotations

import os
import re

import fitz

from ..models import InvoiceItem

A4_PORTRAIT = (595, 842)
A4_LANDSCAPE = (842, 595)


def _place_page(dst: "fitz.Page", src: "fitz.Document", pi: int,
                pw: float, ph: float) -> None:
    page = src[pi]
    r = page.rect                      # 显示尺寸（已包含 /Rotate）
    scale = min(pw / r.width, ph / r.height, 1.0)   # 实际大小优先，放不下才缩
    w, h = r.width * scale, r.height * scale
    x, y = (pw - w) / 2, (ph - h) / 2
    rect = fitz.Rect(x, y, x + w, y + h)
    if (page.rotation or 0) % 360 == 0:
        dst.show_pdf_page(rect, src, pi)             # 矢量保真
    else:
        # /Rotate 页：先渲染成显示方向的高 DPI 位图再嵌入（300 DPI 打印足够清晰）
        zoom = 300 / 72.0
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        dst.insert_image(rect, pixmap=pix)


def export_a4_pdf(items: list[InvoiceItem], out_path: str,
                  progress=None) -> dict:
    """items 须已按期望顺序排好；返回 {pages, file, skipped}"""
    progress = progress or (lambda done, total: None)
    out = fitz.open()
    pages = 0
    skipped = 0
    total = len(items)
    try:
        for idx, it in enumerate(items):
            if not it.has_file or not it.pdf_path or not os.path.isfile(it.pdf_path):
                skipped += 1
                continue
            src = fitz.open(it.pdf_path)
            try:
                for pi in range(len(src)):
                    r = src[pi].rect
                    pw, ph = (A4_LANDSCAPE if r.width > r.height else A4_PORTRAIT)
                    dst = out.new_page(width=pw, height=ph)
                    _place_page(dst, src, pi, pw, ph)
                    pages += 1
            finally:
                src.close()
            progress(idx + 1, total)
        if pages:
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            out.save(out_path, garbage=4, deflate=True)
    finally:
        out.close()
    return {"pages": pages, "file": out_path if pages else "", "skipped": skipped}


def export_trips_pdfs(items: list[InvoiceItem], out_dir: str,
                      trip_labels: dict | None = None,
                      progress=None) -> list[str]:
    """按差旅段逐段导出：每段一份 `分组名_发票打印文件.pdf`。
    只包含该段「参与打印」的票据，顺序与列表一致。返回生成的文件路径列表。"""
    from .trip_grouper import build_trip_tree

    progress = progress or (lambda done, total: None)
    os.makedirs(out_dir, exist_ok=True)
    tree = build_trip_tree(items, labels=trip_labels)
    made: list[str] = []
    for idx, (label, members) in enumerate(tree):
        seq = [m for m in members if m.include_print and m.has_file]
        if not seq:
            continue
        safe = re.sub(r'[\\/:*?"<>|]', "", label).strip() or f"差旅{idx + 1:02d}"
        path = os.path.join(out_dir, f"{safe}_发票打印文件.pdf")
        stats = export_a4_pdf(seq, path)
        if stats["pages"]:
            made.append(path)
        progress(idx + 1, len(tree))
    return made
