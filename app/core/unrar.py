# -*- coding: utf-8 -*-
"""内置 UnRAR.dll（RARLAB 官方免分发限制版，随包携带）的 RAR 解压
用户机器无需安装任何解压软件、全程无弹窗无广告。"""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import (POINTER, WINFUNCTYPE, c_char, c_char_p, c_int, c_long,
                    c_uint, c_void_p, c_wchar, c_wchar_p)

ERAR_END_ARCHIVE = 10       # 正常读完
ERAR_UNKNOWN_FORMAT = 12
ERAR_BAD_DATA = 13
ERAR_MISSING_PASSWORD = 22
RAR_OM_EXTRACT = 1
RAR_SKIP = 0
RAR_TEST = 1                # 仅校验，不落盘
RAR_EXTRACT = 2             # 真正解压
RHDF_DIRECTORY = 0x10

_UNRARCALLBACK = WINFUNCTYPE(c_int, c_uint, c_long, c_long, c_long)


class _OpenData(ctypes.Structure):
    _fields_ = [
        ("ArcName", c_char_p),
        ("ArcNameW", c_wchar_p),
        ("OpenMode", c_uint),
        ("CmtBuf", c_void_p),
        ("CmtBufSize", c_uint),
        ("CmtState", c_int),
        ("Callback", _UNRARCALLBACK),
        ("UserData", c_long),
        ("OpFlags", c_uint),
        ("_pad", c_uint * 32),
    ]


class _HeaderData(ctypes.Structure):
    _fields_ = [
        ("ArcName", c_char * 1024),
        ("ArcNameW", c_wchar * 1024),
        ("FileName", c_char * 1024),
        ("FileNameW", c_wchar * 1024),
        ("Flags", c_uint),
        ("PackSize", c_uint),
        ("UnpSize", c_uint),
        ("HostOS", c_uint),
        ("FileCRC", c_uint),
        ("FileTime", c_uint),
        ("UnpVer", c_uint),
        ("Method", c_uint),
        ("FileAttr", c_uint),
        ("CmtBuf", c_char_p),
        ("CmtBufSize", c_uint),
        ("CmtState", c_int),
        ("Reserved", c_uint * 1024),
    ]


def bundled_dll_path() -> str:
    """随包 UnRAR.dll 位置：exe 旁 tools/（源码运行时为项目根 tools/）"""
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "tools", "UnRAR.dll")


_dll_cache = None


def _get_dll():
    global _dll_cache
    if _dll_cache is None:
        path = bundled_dll_path()
        if not os.path.isfile(path):
            return None
        dll = ctypes.WinDLL(path)
        dll.RAROpenArchiveEx.restype = c_void_p
        dll.RAROpenArchiveEx.argtypes = [POINTER(_OpenData)]
        dll.RARReadHeaderEx.restype = c_int
        dll.RARReadHeaderEx.argtypes = [c_void_p, POINTER(_HeaderData)]
        dll.RARProcessFileW.restype = c_int
        dll.RARProcessFileW.argtypes = [c_void_p, c_int, c_wchar_p, c_wchar_p]
        dll.RARCloseArchive.restype = c_int
        dll.RARCloseArchive.argtypes = [c_void_p]
        dll.RARGetDllVersion.restype = c_int
        _dll_cache = dll
    return _dll_cache


def dll_version() -> int | None:
    dll = _get_dll()
    return dll.RARGetDllVersion() if dll else None


def safe_join(dest_root: str, arcname: str) -> str:
    """压缩包内路径 → 目标绝对路径（安全策略）：
    - 含 .. 段（路径穿越攻击）一律拒绝；
    - 绝对路径/盘符前缀剥离，收进 dest_root 内；
    - 剥离后无有效文件名时拒绝。"""
    arcname = arcname.replace("\\", "/")
    segs = arcname.split("/")
    if any(s == ".." for s in segs):
        raise ValueError(f"不安全的压缩包内路径：{arcname}")
    if arcname.startswith("/") or (segs and ":" in segs[0]):
        segs = segs[1:]                      # 去掉绝对前缀/盘符段
        arcname = "/".join(segs)
    parts = [s for s in segs if s not in ("", ".")]
    if not parts:
        raise ValueError(f"不安全的压缩包内路径：{arcname}")
    full = os.path.abspath(os.path.join(dest_root, *parts))
    root = os.path.abspath(dest_root)
    if not full.startswith(root + os.sep):
        raise ValueError(f"不安全的压缩包内路径：{arcname}")
    return full


def extract_rar(rar_path: str, dest_dir: str) -> list[str]:
    """解压 RAR（含 RAR4/RAR5、Unicode 文件名、子目录）。
    返回解出的文件绝对路径列表；失败抛 RuntimeError。"""
    dll = _get_dll()
    if dll is None:
        raise FileNotFoundError("内置 UnRAR.dll 缺失")
    os.makedirs(dest_dir, exist_ok=True)

    od = _OpenData()
    od.ArcNameW = os.path.abspath(rar_path)
    od.OpenMode = RAR_OM_EXTRACT
    od.CmtBuf = None
    od.CmtBufSize = 0
    h = dll.RAROpenArchiveEx(ctypes.byref(od))
    if not h:
        raise RuntimeError(f"无法打开 RAR：{rar_path}")

    extracted: list[str] = []
    errors: list[str] = []
    try:
        hd = _HeaderData()
        while True:
            rc = dll.RARReadHeaderEx(h, ctypes.byref(hd))
            if rc == ERAR_END_ARCHIVE:
                break
            if rc != 0:
                raise RuntimeError(f"读取 RAR 头失败（错误码 {rc}）")
            name = hd.FileNameW or hd.FileName.decode("gbk", errors="replace")
            try:
                if hd.Flags & RHDF_DIRECTORY:
                    os.makedirs(safe_join(dest_dir, name), exist_ok=True)
                    op, dest_name = RAR_SKIP, None
                else:
                    dest_name = safe_join(dest_dir, name)
                    os.makedirs(os.path.dirname(dest_name), exist_ok=True)
                    op = RAR_EXTRACT
                rc2 = dll.RARProcessFileW(h, op, None, dest_name)
                if rc2 != 0:
                    if rc2 == ERAR_MISSING_PASSWORD:
                        errors.append(f"{name}：加密 RAR 不支持，请先手动解密")
                    else:
                        errors.append(f"{name}：解压失败（错误码 {rc2}）")
                elif dest_name:
                    extracted.append(dest_name)
            except ValueError as e:
                errors.append(str(e))
                dll.RARProcessFileW(h, RAR_SKIP, None, None)
    finally:
        dll.RARCloseArchive(h)
    if errors and not extracted:
        raise RuntimeError("；".join(errors))
    return extracted
