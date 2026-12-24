# -*- coding: utf-8 -*-
"""扫描流水线：扫描 → 转PDF → 提取文本(含OCR) → 识别 → 分类 → 分差旅段
支持增量：按源文件指纹(uid+size+mtime)合并，人工修改过的字段在重扫时保值。"""
from __future__ import annotations

import os
import traceback

from PySide6.QtCore import QThread, Signal

from ..config import Config
from ..models import InvoiceItem, uid_for
from . import classifier, converter, pairing, recognizer, scanner, trip_grouper


def recognize_item(item: InvoiceItem, cfg: Config, log=None) -> None:
    """对单个 item 执行 转换→取文本→识别。
    人工修改过的字段（item.manual_fields）不会被自动结果覆盖。"""
    log = log or (lambda m: None)
    if item.kind == "manual":
        return
    pdf_path = item.pdf_path
    try:
        warn = converter.convert_to_pdf(item.source_path, item.kind, pdf_path)
        item.convert_error = warn or ""
        item.pages, item.landscape = converter.probe_pdf(pdf_path)
    except Exception as e:
        item.convert_error = f"转换失败：{e}"
        return

    text = recognizer.extract_pdf_text(pdf_path)
    item.ocr_used = False
    need_ocr = cfg.get("use_ocr", True) and (
        item.kind == "image" or len(text.strip()) < 20)
    if need_ocr:
        try:
            log(f"OCR 识别：{item.source_name}")
            ocr_text = recognizer.ocr_pdf(pdf_path)
            if ocr_text.strip():
                text = (text + "\n" + ocr_text) if text.strip() else ocr_text
                item.ocr_used = True
        except Exception as e:
            log(f"OCR 失败（{item.source_name}）：{e}")
    item.text = text

    fname = item.source_name
    category, include = classifier.classify(text, fname)
    amount = recognizer.parse_amount(text, fname, category, "")
    rdate, date_text = recognizer.parse_date(text, fname, category)
    time_str = recognizer.parse_time(text, category)
    seller = recognizer.parse_seller(text, category)
    origin, dest = recognizer.parse_route(text, category)
    content = recognizer.parse_content(text, fname, category, seller)

    auto = {"category": category, "amount": amount, "date": rdate,
            "date_text": date_text, "time_str": time_str,
            "seller": seller, "origin": origin,
            "dest": dest, "content": content,
            "invoice_form": classifier.guess_form(item.kind)}
    for k, v in auto.items():
        if k not in item.manual_fields:
            setattr(item, k, v)
    if "include_print" not in item.manual_fields:
        item.include_print = include


def process_sources(sources, output_dir: str, cfg: Config,
                    existing: list[InvoiceItem] | None = None,
                    progress=None, log=None, item_cb=None):
    """处理 SourceFile 列表并与已有 items 增量合并。
    返回 (合并后的 items, errors, stats dict)。"""
    progress = progress or (lambda *a: None)
    log = log or (lambda m: None)
    os.makedirs(output_dir, exist_ok=True)
    temp_dir = os.path.join(output_dir, "_temp", "pdf")
    os.makedirs(temp_dir, exist_ok=True)

    existing_by_uid = {it.uid: it for it in (existing or [])}
    items: list[InvoiceItem] = list(existing or [])
    errors: list[str] = []
    n_new = n_upd = n_kept = 0

    n = len(sources)
    for i, sf in enumerate(sources):
        progress(i, n, os.path.basename(sf.path))
        uid = uid_for(sf.path)
        old = existing_by_uid.get(uid)

        if old is not None and sf.kind != "error" and not old.file_changed(sf.path):
            n_kept += 1
            continue  # 文件没变，保留原 item（含人工修改）

        if old is None:
            item = InvoiceItem(uid=uid, source_path=sf.path, kind=sf.kind,
                               archive_origin=sf.archive_origin)
            items.append(item)
        else:
            item = old
            n_upd += 1
        if old is None:
            n_new += 1

        if sf.kind == "error":
            item.kind = "error"
            item.convert_error = sf.error
            errors.append(f"{sf.path}：{sf.error}")
            if item not in items:
                items.append(item)
            if item_cb:
                item_cb(item)
            continue

        item.kind = sf.kind
        item.archive_origin = sf.archive_origin
        item.pdf_path = os.path.join(temp_dir, f"{uid}.pdf")
        try:
            st = os.stat(sf.path)
            item.src_size, item.src_mtime = st.st_size, st.st_mtime
        except OSError:
            pass
        try:
            recognize_item(item, cfg, log)
        except Exception:
            traceback.print_exc()
            item.convert_error = f"处理失败：{traceback.format_exc(limit=1)}"
            errors.append(f"{sf.path}：{item.convert_error}")
        if item_cb:
            item_cb(item)

    # 网约车发票 ↔ 行程单 配对（金额一致；发票采用行程真实时间）
    pair_stats = pairing.pair_network_ride(items)
    if pair_stats.get("paired"):
        log(f"网约车发票/行程单配对成功 {pair_stats['paired']} 对")
    stats = {"new": n_new, "updated": n_upd, "kept": n_kept,
             "paired": pair_stats.get("paired", 0)}
    progress(n, n, "识别完成")
    return items, errors, stats


def process_folder(scan_dir: str, output_dir: str, cfg: Config,
                   existing: list[InvoiceItem] | None = None,
                   progress=None, log=None, item_cb=None):
    """兼容旧接口：扫描文件夹后走增量处理"""
    progress = progress or (lambda *a: None)
    log = log or (lambda m: None)
    extract_dir = os.path.join(output_dir, "_temp", "extracted")
    os.makedirs(extract_dir, exist_ok=True)
    log(f"扫描文件夹：{scan_dir}")
    sources = scanner.scan_folder(scan_dir, extract_dir, log=log)
    log(f"共发现 {len(sources)} 个文件")
    return process_sources(sources, output_dir, cfg, existing,
                           progress=progress, log=log, item_cb=item_cb)


class ScanWorker(QThread):
    """folder 模式 / files 模式（增量追加）"""
    progress = Signal(int, int, str)
    log = Signal(str)
    done = Signal(list, list, dict)
    failed = Signal(str)

    def __init__(self, output_dir: str, cfg: Config,
                 folder: str | None = None, files: list | None = None,
                 existing: list[InvoiceItem] | None = None, parent=None):
        super().__init__(parent)
        self.output_dir = output_dir
        self.cfg = cfg
        self.folder = folder
        self.files = files or []
        self.existing = existing or []

    def run(self):
        try:
            if self.folder:
                items, errors, stats = process_folder(
                    self.folder, self.output_dir, self.cfg, self.existing,
                    progress=lambda i, n, m: self.progress.emit(i, n, m),
                    log=lambda m: self.log.emit(m),
                    item_cb=None)
            else:
                from .scanner import SourceFile
                ext_map = {".pdf": "pdf", ".ofd": "ofd"}
                sources = []
                for p in self.files:
                    ext = os.path.splitext(p)[1].lower()
                    if ext in ext_map:
                        sources.append(SourceFile(p, ext_map[ext]))
                    elif ext in scanner.IMAGE_EXTS:
                        sources.append(SourceFile(p, "image"))
                    elif ext in scanner.ARCHIVE_EXTS:
                        sources.extend(scanner._extract_archive(
                            p, os.path.join(self.output_dir, "_temp", "extracted"),
                            log=lambda m: self.log.emit(m)))
                items, errors, stats = process_sources(
                    sources, self.output_dir, self.cfg, self.existing,
                    progress=lambda i, n, m: self.progress.emit(i, n, m),
                    log=lambda m: self.log.emit(m))
            self.done.emit(items, errors, stats)
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(str(e))


class PrintWorker(QThread):
    progress = Signal(int, int, str)
    done = Signal(list, list)

    def __init__(self, files: list[tuple[str, str]], printer: str, dpi_cap: int, parent=None):
        super().__init__(parent)
        self.files = files
        self.printer = printer
        self.dpi_cap = dpi_cap
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        from .printing import print_pdfs
        results, notes = print_pdfs(
            self.files, self.printer, self.dpi_cap,
            progress=lambda i, n, m: self.progress.emit(i, n, m),
            cancelled=lambda: self._cancel)
        self.done.emit(results, notes)


class SpoolerWorker(QThread):
    """一键启用打印服务（后台执行，全程反馈，UAC 需用户点【是】）"""
    msg = Signal(str)
    done = Signal(bool, str)

    def run(self):
        from . import printers
        ok, m = printers.ensure_spooler(progress=lambda s: self.msg.emit(s))
        self.done.emit(ok, m)
