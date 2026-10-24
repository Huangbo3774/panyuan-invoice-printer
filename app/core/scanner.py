# -*- coding: utf-8 -*-
"""文件夹扫描：收集发票文件 + 解压压缩包
用户机器零依赖：ZIP 原生（兼容国内工具的 GBK 中文文件名）、7Z 原生（py7zr）、
RAR 走随包 UnRAR.dll（无弹窗、无广告、无需安装任何解压软件）。"""
from __future__ import annotations

import os
import shutil
import subprocess
import zipfile
from dataclasses import dataclass

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
DOC_EXTS = {".pdf", ".ofd"}
ARCHIVE_EXTS = {".zip", ".7z", ".rar"}
# 扫描时忽略的目录名（自身输出、系统目录）
SKIP_DIRS = {"_temp", "_输出", "__pycache__", "$RECYCLE.BIN", "System Volume Information"}
MAX_FILE_MB = 100  # 超过的文件直接跳过（发票不会这么大）
CREATE_NO_WINDOW = 0x08000000


@dataclass
class SourceFile:
    path: str
    kind: str            # pdf / ofd / image / error
    archive_origin: str = ""
    error: str = ""


def find_7z() -> str | None:
    for p in (shutil.which("7z"), shutil.which("7z.exe"),
              r"C:\Program Files\7-Zip\7z.exe",
              r"C:\Program Files (x86)\7-Zip\7z.exe"):
        if p and os.path.isfile(p):
            return p
    return None


def scan_folder(folder: str, extract_root: str | None = None,
                log=print) -> list[SourceFile]:
    """递归扫描 folder，返回发票文件列表。压缩包解压到 extract_root 下再扫。"""
    results: list[SourceFile] = []
    folder = os.path.abspath(folder)
    extract_root = os.path.abspath(extract_root or os.path.join(folder, "_temp", "extracted"))

    for root, dirs, files in os.walk(folder):
        # 跳过隐藏目录、系统目录和我们自己的解压输出目录
        dirs[:] = [d for d in dirs
                   if d not in SKIP_DIRS and not d.startswith((".", "$"))]
        if os.path.abspath(root).startswith(extract_root):
            dirs[:] = []
            continue
        for fn in sorted(files):
            if fn.startswith("~$") or fn.startswith("."):
                continue
            ext = os.path.splitext(fn)[1].lower()
            full = os.path.join(root, fn)
            try:
                if os.path.getsize(full) > MAX_FILE_MB * 1024 * 1024:
                    continue
            except OSError:
                continue
            if ext in DOC_EXTS or ext in IMAGE_EXTS:
                kind = {"pdf": "pdf", "ofd": "ofd"}.get(ext.lstrip("."), "image")
                results.append(SourceFile(full, kind))
            elif ext in ARCHIVE_EXTS:
                results.extend(_extract_archive(full, extract_root, log))

    # 去重（同一文件可能被重复发现）
    seen = set()
    uniq = []
    for sf in results:
        if sf.path not in seen:
            seen.add(sf.path)
            uniq.append(sf)
    return uniq


def _fix_gbk_name(info: zipfile.ZipInfo) -> str:
    """国内压缩工具（好压/微信传输等）常用 GBK 编码文件名且不带 UTF-8 标志位，
    zipfile 会误按 cp437 解码成乱码——还原为 GBK 中文名。"""
    if info.flag_bits & 0x800:
        return info.filename                     # 本来就是 UTF-8
    try:
        return info.filename.encode("cp437").decode("gbk")
    except (UnicodeEncodeError, UnicodeDecodeError, LookupError):
        return info.filename


def _extract_zip(archive: str, dest: str) -> None:
    """ZIP 解压：GBK 中文名兼容 + 路径穿越防护"""
    from .unrar import safe_join
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = _fix_gbk_name(info)
            try:
                target = safe_join(dest, name)
            except ValueError:
                continue                         # 恶意/异常路径直接跳过
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)


def _extract_7z(archive: str, dest: str) -> None:
    import py7zr
    with py7zr.SevenZipFile(archive) as z:
        z.extractall(path=dest)


def _extract_rar_with_7z(sevenz: str, archive: str, dest: str) -> None:
    r = subprocess.run([sevenz, "x", "-y", f"-o{dest}", archive],
                       capture_output=True, timeout=300,
                       creationflags=CREATE_NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError("7-Zip 解压失败")


def _extract_archive(archive: str, extract_root: str, log) -> list[SourceFile]:
    """解压 zip/7z/rar 并返回其中的发票文件"""
    base = os.path.join(extract_root, os.path.splitext(os.path.basename(archive))[0])
    dest = base
    n = 1
    while os.path.exists(dest):
        dest = f"{base}_{n}"
        n += 1
    os.makedirs(dest, exist_ok=True)
    ext = os.path.splitext(archive)[1].lower()
    try:
        if ext == ".zip":
            _extract_zip(archive, dest)
        elif ext == ".7z":
            _extract_7z(archive, dest)
        elif ext == ".rar":
            from .unrar import extract_rar
            try:
                extract_rar(archive, dest)       # 首选：随包 UnRAR.dll（零依赖）
            except FileNotFoundError:
                sevenz = find_7z()               # 备选：用户机器上装了 7-Zip
                if not sevenz:
                    return [SourceFile(archive, "error",
                                       error="RAR 解压组件缺失（tools/UnRAR.dll 未随包）")]
                _extract_rar_with_7z(sevenz, archive, dest)
        log(f"已解压压缩包：{os.path.basename(archive)}")
    except Exception as e:
        return [SourceFile(archive, "error", error=f"解压失败：{e}")]

    out = []
    for root, dirs, files in os.walk(dest):
        for fn in sorted(files):
            fe = os.path.splitext(fn)[1].lower()
            full = os.path.join(root, fn)
            if fe in DOC_EXTS:
                out.append(SourceFile(full, fe.lstrip("."), archive_origin=archive))
            elif fe in IMAGE_EXTS:
                out.append(SourceFile(full, "image", archive_origin=archive))
    if not out:
        out.append(SourceFile(archive, "error", error="压缩包内未发现发票文件"))
    return out
