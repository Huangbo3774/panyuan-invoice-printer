# -*- coding: utf-8 -*-
"""导出合并 PDF：按列表顺序把票据拼成一份 A4 PDF。

每张票据 = 一张 A4 页面：横版票据用 A4 横向、竖版用纵向，票面按实际大小居中；
票面大于 A4 时等比缩小。把这份 PDF 发给别人，用任何 PDF 阅读器选「实际大小」
打印即可得到与软件直接打印完全一致的效果。
"""
from __future__ import annotations

import os

import fitz

from ..models import InvoiceItem

A4_PORTRAIT = (595, 842)
A4_LANDSCAPE = (842, 595)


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
                    page = src[pi]
                    r = page.rect
                    pw, ph = (A4_LANDSCAPE if r.width > r.height else A4_PORTRAIT)
                    dst = out.new_page(width=pw, height=ph)
                    scale = min(pw / r.width, ph / r.height, 1.0)   # 实际大小优先
                    w, h = r.width * scale, r.height * scale
                    x, y = (pw - w) / 2, (ph - h) / 2
                    dst.show_pdf_page(fitz.Rect(x, y, x + w, y + h), src, pi)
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
