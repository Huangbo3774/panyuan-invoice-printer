# -*- coding: utf-8 -*-
"""打印引擎：A4 纸、实际大小、自动横竖版（原生 Win32 GDI，可在后台线程运行）

原理：
- 以打印机设备 DPI（受 dpi_cap 限制）用 PyMuPDF 渲染页面位图；
- StretchDIBits 按设备像素精确映射（1pt = dpi/72 px），保证票面按真实物理尺寸打印；
- 页宽>页高 → DEVMODE 横版；若驱动不接受横版则自动旋转位图以竖版兜底；
- 超出可打印区域时等比缩小并提示。
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

import fitz
import numpy as np
import win32con
import win32gui
import win32print
import win32ui

gdi32 = ctypes.windll.gdi32

SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
DMPAPER_A4 = 9
DMORIENT_PORTRAIT = 1
DMORIENT_LANDSCAPE = 2
DM_ORIENTATION = 0x1
DM_PAPERSIZE = 0x2


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


def _get_devmode(printer_name: str, landscape: bool):
    h = win32print.OpenPrinter(printer_name)
    try:
        pr = win32print.GetPrinter(h, 2)
        dm = pr["pDevMode"]
        dm.PaperSize = DMPAPER_A4
        dm.Fields = (getattr(dm, "Fields", 0) | DM_PAPERSIZE | DM_ORIENTATION)
        dm.Orientation = DMORIENT_LANDSCAPE if landscape else DMORIENT_PORTRAIT
        return dm
    finally:
        win32print.ClosePrinter(h)


def _render_page(page: "fitz.Page", dpi: int, rotate: bool) -> tuple[bytes, int, int]:
    """渲染为 BGR 顶朝下排列(负高) 的 24bpp DIB 数据 (bits, w, h)"""
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB, alpha=False)
    h, w = pix.height, pix.width
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(h, w, 3)
    arr = arr[::-1, :, ::-1]                      # 垂直翻转 + RGB→BGR
    if rotate:
        arr = np.rot90(arr, -1)                   # 顺时针 90°
        h, w = arr.shape[:2]
    stride = (w * 3 + 3) & ~3                     # 行按 4 字节对齐
    if stride == w * 3:
        bits = arr.tobytes()
    else:
        buf = np.zeros((h, stride), dtype=np.uint8)
        buf[:, :w * 3] = arr.reshape(h, w * 3)
        bits = buf.tobytes()
    return bits, w, h


def _stretch_dib(hdc, bits: bytes, w: int, h: int, dx: int, dy: int, dw: int, dh: int) -> int:
    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h
    bmi.biPlanes = 1
    bmi.biBitCount = 24
    bmi.biCompression = 0
    bmi.biSizeImage = len(bits)
    return gdi32.StretchDIBits(
        hdc, dx, dy, dw, dh, 0, 0, w, h,
        bits, ctypes.byref(bmi), DIB_RGB_COLORS, SRCCOPY)


def _print_one_pdf(pdf_path: str, display: str, printer: str, dpi_cap: int,
                   cancelled, notes: list[str]) -> str | None:
    """打印单个 PDF（可能按横竖版拆成多个打印任务）。返回错误或 None。"""
    doc = fitz.open(pdf_path)
    try:
        # 按连续同方向分 run
        runs: list[tuple[bool, list[int]]] = []
        for i in range(len(doc)):
            r = doc[i].rect
            landscape = r.width > r.height
            if runs and runs[-1][0] == landscape:
                runs[-1][1].append(i)
            else:
                runs.append((landscape, [i]))

        for run_idx, (landscape, page_ids) in enumerate(runs):
            dm = _get_devmode(printer, landscape)
            hdc = win32gui.CreateDC("WINSPOOL", printer, dm)
            if not hdc:
                return f"无法打开打印设备 {printer}"
            try:
                dev_dpi = win32gui.GetDeviceCaps(hdc, win32con.LOGPIXELSX)
                printable_w = win32gui.GetDeviceCaps(hdc, win32con.HORZRES)
                printable_h = win32gui.GetDeviceCaps(hdc, win32con.VERTRES)
                eff_landscape = printable_w > printable_h
                rotate_fallback = landscape and not eff_landscape
                if rotate_fallback:
                    notes.append(f"{display}：打印机不支持横版，已旋转打印")

                dc = win32ui.CreateDCFromHandle(hdc)
                job = display if len(runs) == 1 else f"{display} ({run_idx + 1}/{len(runs)})"
                dc.StartDoc(job)
                try:
                    for pi in page_ids:
                        if cancelled():
                            return "已取消"
                        page = doc[pi]
                        rect = page.rect
                        render_dpi = min(dev_dpi, dpi_cap) or 300
                        bits, w, h = _render_page(page, render_dpi, rotate_fallback)
                        # 实际大小：1pt = dev_dpi/72 设备像素
                        dw = round(rect.width * dev_dpi / 72)
                        dh = round(rect.height * dev_dpi / 72)
                        if rotate_fallback:
                            dw, dh = dh, dw
                        if dw > printable_w or dh > printable_h:
                            s = min(printable_w / dw, printable_h / dh)
                            dw, dh = round(dw * s), round(dh * s)
                            notes.append(f"{display}：页面超出 A4 可打印区，已等比缩小")
                        dx = max(0, (printable_w - dw) // 2)
                        dy = max(0, (printable_h - dh) // 2)
                        dc.StartPage()
                        _stretch_dib(hdc, bits, w, h, dx, dy, dw, dh)
                        dc.EndPage()
                finally:
                    dc.EndDoc()
            finally:
                win32gui.DeleteDC(hdc)
        return None
    finally:
        doc.close()


def print_pdfs(files: list[tuple[str, str]], printer: str, dpi_cap: int = 600,
               progress=None, cancelled=None) -> tuple[list[tuple[str, str | None]], list[str]]:
    """批量打印。files: [(pdf_path, display_name)]，按列表顺序。
    返回 ([(display, err|None)], 提示信息列表)。"""
    cancelled = cancelled or (lambda: False)
    progress = progress or (lambda i, n, msg: None)
    results: list[tuple[str, str | None]] = []
    notes: list[str] = []
    total = len(files)
    for i, (path, display) in enumerate(files):
        progress(i, total, display)
        try:
            err = _print_one_pdf(path, display, printer, dpi_cap, cancelled, notes)
        except Exception as e:
            err = str(e)
        results.append((display, err))
        if cancelled():
            break
    progress(total, total, "完成")
    return results, notes


def make_test_pdf(path: str) -> str:
    """生成一页测试 PDF（横竖框线 + 文字），用于验证打印效果"""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.draw_rect(fitz.Rect(40, 40, 555, 800), color=(0.2, 0.5, 1), width=2)
    page.insert_textbox(fitz.Rect(60, 80, 535, 200),
                        "磐远发票批量打印助手 - 打印测试页\n\nA4 竖版 · 实际大小校准\n外框边缘即为内容边界",
                        fontsize=22, align=fitz.TEXT_ALIGN_CENTER)
    doc.save(path)
    doc.close()
    return path
