# -*- coding: utf-8 -*-
"""格式转换：图片 / OFD / PDF → 统一工作 PDF"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import threading
import zipfile

import fitz  # PyMuPDF

_chdir_lock = threading.Lock()   # easyofd 依赖进程 cwd，转换期间需要串行并切到安全目录


def silence_easyofd_logs():
    try:
        from loguru import logger
        logger.remove()
    except Exception:
        pass


def convert_to_pdf(source_path: str, kind: str, dest_pdf: str) -> str:
    """把源文件转成 PDF 写入 dest_pdf，返回警告信息（空串为完全成功）。"""
    if kind == "pdf":
        doc = fitz.open(source_path)
        if doc.needs_pass:
            raise ValueError("PDF 已加密，无法处理")
        doc.close()
        shutil.copyfile(source_path, dest_pdf)
        return ""
    if kind == "image":
        return _image_to_pdf(source_path, dest_pdf)
    if kind == "ofd":
        return _ofd_to_pdf(source_path, dest_pdf)
    raise ValueError(f"不支持的类型 {kind}")


def _image_to_pdf(src: str, dest: str) -> str:
    """图片 → A4 PDF（图片等比缩放居中，留 30pt 边距）。
    拍照的纸质发票本身无确定物理尺寸，按整页排版便于打印。"""
    img = fitz.Pixmap(src)
    if img.alpha or img.colorspace is None or img.colorspace.n > 3:
        pix = fitz.Pixmap(fitz.csRGB, img)
    else:
        pix = img
    landscape = pix.width > pix.height
    a4_w, a4_h = (842, 595) if landscape else (595, 842)
    doc = fitz.open()
    page = doc.new_page(width=a4_w, height=a4_h)
    margin = 30
    avail_w, avail_h = a4_w - margin * 2, a4_h - margin * 2
    scale = min(avail_w / pix.width, avail_h / pix.height)
    w, h = pix.width * scale, pix.height * scale
    x, y = (a4_w - w) / 2, (a4_h - h) / 2
    page.insert_image(fitz.Rect(x, y, x + w, y + h), pixmap=pix)
    doc.save(dest, garbage=4, deflate=True)
    doc.close()
    return "图片发票，请人工核对金额"


def _read_ofd_physical_boxes(ofd_path: str) -> list[tuple[float, float]] | None:
    """从 OFD 包中读每页 PhysicalBox，返回 [(宽pt, 高pt)]。
    规范单位是 0.1mm（如 2100 1058），但部分航司开具的文件直接写毫米
    （如 210 297）——按数值是否落在合理票面范围自适应判断单位。"""
    try:
        boxes = []
        with zipfile.ZipFile(ofd_path) as zf:
            names = zf.namelist()
            doc_xml = next((n for n in names if re.match(r"^(.*/)?Doc_\d+/Document\.xml$", n)), None)
            if not doc_xml:
                return None
            content = zf.read(doc_xml).decode("utf-8", errors="ignore")
            # 每页一个 <ofd:Page ...><ofd:Area><ofd:PhysicalBox>x y w h</...>
            for m in re.finditer(r"PhysicalBox[\"'>\s]+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", content):
                raw_w, raw_h = float(m.group(3)), float(m.group(4))
                if 50 <= raw_w / 10 <= 350 and raw_h / 10 >= 20:
                    w_mm, h_mm = raw_w / 10, raw_h / 10     # 规范 0.1mm 单位
                elif 50 <= raw_w <= 350 and raw_h >= 20:
                    w_mm, h_mm = raw_w, raw_h               # 厂商按毫米直写
                else:
                    continue
                boxes.append((w_mm / 25.4 * 72, h_mm / 25.4 * 72))
        return boxes or None
    except Exception:
        return None


def _ofd_to_pdf(src: str, dest: str) -> str:
    """OFD 转 PDF。easyofd 输出页尺寸不可靠，按 OFD 规范的 PhysicalBox
    （0.1mm 单位）归一化到真实物理尺寸，保证按实际大小打印准确。"""
    import contextlib
    import io

    silence_easyofd_logs()
    from easyofd.ofd import OFD

    src_abs = os.path.abspath(src)
    old_cwd = os.getcwd()
    # easyofd 用 split('.')[0] 推导解压目录，cwd 含"."时会把文件解到用户主目录
    safe_dir = tempfile.mkdtemp(prefix="easyofd_")
    os.chdir(safe_dir)
    try:
        ofd = OFD()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            ofd.read(src_abs, fmt="path")
            pdfs = ofd.to_pdf()
        if isinstance(pdfs, list):
            if not pdfs:
                raise ValueError("OFD 转换结果为空")
            raw = bytes(pdfs[0] if not isinstance(pdfs[0], list) else pdfs[0][0])
        else:
            raw = bytes(pdfs)
    finally:
        os.chdir(old_cwd)
        shutil.rmtree(safe_dir, ignore_errors=True)

    tmp_raw = dest + ".raw"
    with open(tmp_raw, "wb") as f:
        f.write(raw)
    src_doc = fitz.open(tmp_raw)

    boxes = _read_ofd_physical_boxes(src)
    out = fitz.open()
    for i in range(len(src_doc)):
        if boxes and i < len(boxes):
            w_pt, h_pt = boxes[i]
        else:
            r = src_doc[i].rect
            # 兜底：页面超过 A4 横版则等比缩到 A4
            max_pt = 842.0
            if max(r.width, r.height) > max_pt:
                s = max_pt / max(r.width, r.height)
                w_pt, h_pt = r.width * s, r.height * s
            else:
                w_pt, h_pt = r.width, r.height
        page = out.new_page(width=w_pt, height=h_pt)
        page.show_pdf_page(fitz.Rect(0, 0, w_pt, h_pt), src_doc, i)
    out.save(dest, garbage=4, deflate=True)
    out.close()
    src_doc.close()
    os.remove(tmp_raw)
    return ""


def probe_pdf(pdf_path: str) -> tuple[int, bool]:
    """返回 (页数, 首页是否横版)"""
    doc = fitz.open(pdf_path)
    try:
        r = doc[0].rect
        return len(doc), r.width > r.height
    finally:
        doc.close()
