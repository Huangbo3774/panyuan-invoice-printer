# -*- coding: utf-8 -*-
"""文件安全删除：走 Windows 回收站（FOF_ALLOWUNDO），误删可恢复。"""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

FO_DELETE = 3
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOERRORUI = 0x0400


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", ctypes.c_ushort),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


def recycle_file(path: str) -> bool:
    """把文件移入回收站（而非永久删除）。返回是否成功。"""
    p = os.path.abspath(path)
    if not os.path.isfile(p):
        return False
    # pFrom 需要双 NUL 结尾：create_unicode_buffer 自带尾部 NUL，再补一个
    buf = ctypes.create_unicode_buffer(p + "\0", len(p) + 2)
    op = _SHFILEOPSTRUCTW()
    op.wFunc = FO_DELETE
    op.pFrom = ctypes.cast(buf, wintypes.LPCWSTR)
    op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
    try:
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    except Exception:
        return False
    return res == 0 and not op.fAnyOperationsAborted and not os.path.exists(p)


def remove_quietly(path: str) -> None:
    """永久删除本软件自己生成的临时/输出文件（不告警）"""
    try:
        if path and os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass
