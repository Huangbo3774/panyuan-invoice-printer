# -*- coding: utf-8 -*-
"""Excel 台账生成：完全复刻用户现有《报销202610.xlsx》格式
（列结构、每段差旅序号重排、段间空行、等线11号居中、日期单元格格式）"""
from __future__ import annotations

import os
import re
from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from ..models import InvoiceItem
from .trip_grouper import build_trip_tree

HEADERS = ["序号", "费用类型", "科目类型", "金额", "业务发生时间", "出发地",
           "到达地", "住宿区域和时长", "备注", "发票类型", "是否已有"]
COL_WIDTHS = [6, 10, 14, 10, 22, 18, 18, 24, 14, 10, 8]
DATE_FMT = 'yyyy"年"m"月"d"日";@'
FONT = Font(name="等线", size=11)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _nights(date_text: str) -> int | None:
    """从 '2026/6/8-2026/6/11' / '6-12至6-18' 型文本推算晚数"""
    def pd_(s, year=None):
        m = re.search(r"(\d{4})[./年-](\d{1,2})[./月-](\d{1,2})", s)
        if m:
            y, mo, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            m2 = re.search(r"(\d{1,2})[-/.月](\d{1,2})", s)
            if not (m2 and year):
                return None
            y, mo, dd = year, int(m2.group(1)), int(m2.group(2))
        try:
            return date(y, mo, dd)
        except ValueError:
            return None

    parts = re.split(r"\s*[至到~—]\s*", date_text)
    if len(parts) != 2 and ("/" in date_text or "年" in date_text):
        parts = date_text.split("-", 1)      # '2026/6/8-2026/6/11' 型
    if len(parts) == 2:
        year = None
        for p in parts:
            m = re.search(r"(20\d{2})", p)
            if m:
                year = int(m.group(1))
                break
        if year is None:
            year = date.today().year
        a = pd_(parts[0], year)
        b = pd_(parts[1], year)
        if a and b and (b - a).days > 0:
            return (b - a).days
    return None


def _hotel_desc(item: InvoiceItem) -> str:
    short = re.sub(r"(股份|有限责任)?有限公司$", "", item.seller or "")
    n = _nights(item.date_text) if item.date_text else None
    if short and n:
        return f"{short}*{n}晚"
    if short:
        return short
    return item.date_text or ""


def is_ledger_item(it: InvoiceItem) -> bool:
    """报销单（审批附件）和转换失败的文件不入台账；手工登记票据入台账"""
    if it.content == "报销单":
        return False
    if it.kind != "manual" and it.convert_error and not it.pdf_path:
        return False
    return True


def dedupe_pairs(items: list[InvoiceItem]) -> list[InvoiceItem]:
    """发票+行程单成对出现（滴滴、高速票）：按（类别,金额,日期）分组后
    发票与行程单一一配对抵消，行数 = max(发票数, 行程单数)。
    同日两对同额高速票（去/返程）会保留两行，不会误合并。"""
    pair_cats = {"网约车", "出租车", "过路费"}
    buckets: dict[tuple, list[InvoiceItem]] = {}
    rest: list[InvoiceItem] = []
    for it in items:
        if not is_ledger_item(it):
            continue
        if it.category in pair_cats and it.amount is not None and it.date is not None:
            buckets.setdefault((it.category, round(it.amount, 2), it.date), []).append(it)
        else:
            rest.append(it)

    def is_stmt(it: InvoiceItem) -> bool:
        return "行程单" in it.content

    out = list(rest)
    for members in buckets.values():
        invs = [m for m in members if not is_stmt(m)]
        stmts = [m for m in members if is_stmt(m)]
        keep = invs if len(invs) >= len(stmts) else stmts
        for k in keep:
            out.append(k)
    return out


def generate_ledger(items: list[InvoiceItem], output_dir: str,
                    subject_map: dict[str, str]) -> str:
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"

    for col, (h, w) in enumerate(zip(HEADERS, COL_WIDTHS), start=1):
        c = ws.cell(row=1, column=col, value=h)
        c.font = FONT
        c.alignment = CENTER
        ws.column_dimensions[get_column_letter(col)].width = w
    ws.freeze_panes = "A2"

    row = 2
    tree = build_trip_tree(dedupe_pairs(items))
    for t_idx, (_label, members) in enumerate(tree):
        seq = 0
        for it in members:
            seq += 1
            occ = it.date_text if (it.category == "住宿" and it.date_text) else (
                it.date if it.date else it.date_text)
            values = [seq, "差旅费", subject_map.get(it.category, "其他"),
                      it.amount if it.amount is not None else "",
                      occ, it.origin or "", it.dest or "",
                      _hotel_desc(it) if it.category == "住宿" else "",
                      it.note or "", it.invoice_form, "是"]
            for col, v in enumerate(values, start=1):
                c = ws.cell(row=row, column=col, value=v)
                c.font = FONT
                c.alignment = CENTER
                if col == 5 and isinstance(v, (date, datetime)):
                    c.number_format = DATE_FMT
                if col == 4 and isinstance(v, float):
                    c.number_format = "0.00" if v != int(v) else "General"
            row += 1
        if t_idx != len(tree) - 1:
            row += 1  # 段间空行

    out = os.path.join(output_dir, f"报销台账_{datetime.now():%Y%m%d_%H%M}.xlsx")
    wb.save(out)
    return out
