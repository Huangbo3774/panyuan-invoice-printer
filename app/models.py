# -*- coding: utf-8 -*-
"""数据模型：一张发票 = 一个 InvoiceItem
uid 为源文件绝对路径的指纹，跨多次扫描保持稳定，用于增量合并与人工修改保值。"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from datetime import date, datetime

# 允许人工修改且重扫/重新识别时要保值的字段
_MANUAL_FIELDS = ("amount", "date", "date_text", "category", "content", "seller",
                  "origin", "dest", "invoice_form", "note", "include_print")


def uid_for(source_path: str) -> str:
    return hashlib.sha1(os.path.abspath(source_path).lower().encode("utf-8")).hexdigest()[:12]


@dataclass
class InvoiceItem:
    uid: str
    source_path: str                 # 原始文件（绝不修改）；手工登记票据为空
    kind: str = "pdf"                # pdf / ofd / image / manual(手工登记)
    archive_origin: str = ""

    pdf_path: str = ""               # 工作副本 PDF（_temp 下）
    convert_error: str = ""
    text: str = ""
    ocr_used: bool = False
    src_size: int = 0                # 源文件指纹：变更检测
    src_mtime: float = 0.0

    amount: float | None = None
    date: date | None = None
    date_text: str = ""              # 原始日期串（住宿区间等）
    time_str: str = ""               # 发车/起飞/上车时间 HH:MM（同日排序用）
    category: str = "其他"
    content: str = "发票"
    seller: str = ""
    origin: str = ""
    dest: str = ""
    invoice_form: str = "电子发票"
    note: str = ""                   # 备注（进台账“备注”列）
    pages: int = 1
    landscape: bool = False

    trip: int = -1
    trip_manual: bool = False        # 用户手动指定过差旅段
    order: int | None = None         # 段内手动排序（拖拽产生）
    include_print: bool = True
    edited: bool = False
    manual_fields: set = field(default_factory=set)   # 人工修改过的字段名
    final_path: str = ""
    printed: bool = False
    paired_uid: str = ""             # 配对票据（网约车：发票↔行程单互指）

    # ---------------------------------------------------------------- 工具
    @property
    def has_file(self) -> bool:
        return self.kind != "manual" and bool(self.pdf_path)

    @property
    def source_name(self) -> str:
        return os.path.basename(self.source_path) if self.source_path else "手工登记"

    @property
    def display_name(self) -> str:
        if self.final_path:
            return os.path.basename(self.final_path)
        name = self.source_name
        if self.kind == "manual":
            d = self.date.strftime("%Y%m%d") if self.date else "未注日期"
            return f"{d}-{self.category}-{self.content}(手工)"
        if self.convert_error:
            return f"⚠ {name}"
        return name

    def file_changed(self, path: str) -> bool:
        """同一 uid 的源文件内容是否变了（大小或修改时间）"""
        try:
            st = os.stat(path)
            return st.st_size != self.src_size or st.st_mtime != self.src_mtime
        except OSError:
            return False

    def regroup_signals(self) -> tuple:
        return (self.date or date(9999, 12, 31), self.source_name)

    # ---------------------------------------------------------------- 会话存取
    def to_dict(self) -> dict:
        return {
            "uid": self.uid, "source_path": self.source_path, "kind": self.kind,
            "archive_origin": self.archive_origin, "pdf_path": self.pdf_path,
            "convert_error": self.convert_error, "src_size": self.src_size,
            "src_mtime": self.src_mtime, "amount": self.amount,
            "date": self.date.isoformat() if self.date else None,
            "date_text": self.date_text, "time_str": self.time_str,
            "category": self.category,
            "content": self.content, "seller": self.seller,
            "origin": self.origin, "dest": self.dest,
            "invoice_form": self.invoice_form, "note": self.note,
            "pages": self.pages, "landscape": self.landscape, "trip": self.trip,
            "trip_manual": self.trip_manual, "order": self.order,
            "include_print": self.include_print, "edited": self.edited,
            "manual_fields": sorted(self.manual_fields),
            "final_path": self.final_path, "printed": self.printed,
            "paired_uid": self.paired_uid,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "InvoiceItem":
        it = cls(uid=d["uid"], source_path=d.get("source_path", ""),
                 kind=d.get("kind", "pdf"))
        for k in ("archive_origin", "pdf_path", "convert_error", "date_text",
                  "category", "content", "seller", "origin", "dest",
                  "invoice_form", "note", "final_path"):
            setattr(it, k, d.get(k, "") or "")
        it.time_str = d.get("time_str", "") or ""
        it.amount = d.get("amount")
        if d.get("date"):
            try:
                it.date = date.fromisoformat(d["date"])
            except ValueError:
                it.date = None
        it.src_size = d.get("src_size", 0)
        it.src_mtime = d.get("src_mtime", 0.0)
        it.pages = d.get("pages", 1)
        it.landscape = d.get("landscape", False)
        it.trip = d.get("trip", -1)
        it.trip_manual = d.get("trip_manual", False)
        it.order = d.get("order")
        it.include_print = d.get("include_print", True)
        it.edited = d.get("edited", False)
        it.manual_fields = set(d.get("manual_fields", []))
        it.printed = d.get("printed", False)
        it.paired_uid = d.get("paired_uid", "") or ""
        return it
