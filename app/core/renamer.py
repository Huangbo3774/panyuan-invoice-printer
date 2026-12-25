# -*- coding: utf-8 -*-
"""一键命名：模板化重命名并归档到差旅文件夹。

与人工操作协同的规则（灵活、不覆盖用户的劳动成果）：
- 记录 manifest（本软件生成过的所有文件）；
- 用户手动改名/移动过的输出文件 → 自动认领为新位置，尊重用户命名，不产生重复；
- 用户删掉的输出文件 → 从工作副本自愈重建；
- 只清理“自己生成且已失效”的文件，绝不碰用户手工放入的文件。"""
from __future__ import annotations

import json
import os
import re
import shutil

from ..models import InvoiceItem

_ILLEGAL = re.compile(r'[\\/:*?"<>|\r\n\t]')


def _manifest_path(output_dir: str) -> str:
    return os.path.join(output_dir, "_temp", "manifest.json")


def load_manifest(output_dir: str) -> dict:
    p = _manifest_path(output_dir)
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_manifest(output_dir: str, manifest: dict) -> None:
    os.makedirs(os.path.dirname(_manifest_path(output_dir)), exist_ok=True)
    with open(_manifest_path(output_dir), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)


def sanitize(name: str) -> str:
    name = _ILLEGAL.sub("", name)
    name = re.sub(r"\s{2,}", " ", name).strip(" .")
    return name or "未命名"


def fmt_amount(v: float | None) -> str:
    if v is None:
        return "未知金额"
    return f"{int(v)}" if abs(v - round(v)) < 1e-6 else f"{v:.2f}"


def build_name(item: InvoiceItem, template: str) -> str:
    date_s = item.date.strftime("%Y%m%d") if item.date else "未识别日期"
    tokens = {
        "date": date_s,
        "amount": fmt_amount(item.amount),
        "category": item.category or "其他",
        "content": item.content or "",
        "seller": item.seller or "",
        "route": (f"{item.origin}至{item.dest}" if (item.origin or item.dest) else ""),
    }
    name = template
    for k, v in tokens.items():
        name = name.replace("{" + k + "}", v)
    name = re.sub(r"[-_ ]{2,}", "-", name)
    return sanitize(name)


def _md5(path: str) -> str:
    import hashlib
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _find_moved_file(output_dir: str, old_path: str, ref_pdf: str) -> str | None:
    """输出文件被用户移动/改名后找回来：
    ① 同名文件仍在输出目录某处；② 内容指纹（大小+MD5）完全一致的唯一文件。
    ref_pdf 为工作副本（输出文件是它的精确拷贝），内容比对以此为准。"""
    if not old_path:
        return None
    base = os.path.basename(old_path)
    ref_size = ref_md5 = None
    try:
        ref_size = os.path.getsize(ref_pdf)
    except OSError:
        pass
    by_name = None
    by_content = []
    for root, _dirs, files in os.walk(output_dir):
        if "_temp" in root.split(os.sep):
            continue
        for fn in files:
            full = os.path.join(root, fn)
            if by_name is None and fn == base:
                by_name = full
            if ref_size is not None:
                try:
                    if os.path.getsize(full) == ref_size:
                        if ref_md5 is None:
                            ref_md5 = _md5(ref_pdf)
                        if _md5(full) == ref_md5:
                            by_content.append(full)
                except OSError:
                    continue
    if by_name:
        return by_name
    if len(by_content) == 1:
        return by_content[0]
    return None


def _safe_remove(path: str, output_dir: str, protected: set[str]) -> bool:
    """【铁律】只允许删除输出目录之内、且不是任何票据源文件的文件。
    任何越出输出目录的删除请求一律拒绝——源文件永远不可能被清理逻辑误删。"""
    try:
        p = os.path.normcase(os.path.abspath(path))
        root = os.path.normcase(os.path.abspath(output_dir))
    except (TypeError, OSError):
        return False
    if not p.startswith(root + os.sep):
        return False
    if p in protected:
        return False
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def apply_renames(items: list[InvoiceItem], output_dir: str,
                  template: str, trip_labels: dict | None = None) -> dict:
    """把工作 PDF 归档到 输出目录/差旅NN_xxx/<名称>.pdf，处理用户手动增删改移。
    trip_labels：用户重命名过的分组名 {段号: 名称}（同步输出文件夹名）。
    返回统计 {ok, fail, adopted, healed, cleaned}。"""
    from .trip_grouper import build_trip_tree

    manifest = load_manifest(output_dir)
    stats = {"ok": 0, "fail": 0, "adopted": 0, "healed": 0, "cleaned": 0}
    # 永远不删除任何票据的源文件（无论它位于哪里）
    protected = {os.path.normcase(os.path.abspath(it.source_path))
                 for it in items if it.source_path}

    tree = build_trip_tree(items, labels=trip_labels)
    folder_of: dict[str, str] = {}
    for label, members in tree:
        folder = os.path.join(output_dir, label)
        os.makedirs(folder, exist_ok=True)
        for it in members:
            folder_of[it.uid] = folder

    used_names: dict[str, int] = {}
    final_paths: set[str] = set()

    for it in items:
        if not it.has_file or (it.convert_error and not it.pdf_path):
            stats["fail"] += 1
            continue
        try:
            old_final = it.final_path or manifest.get(it.uid, "")
            base = build_name(it, template)
            key = base.lower()
            used_names[key] = used_names.get(key, 0) + 1
            final = base if used_names[key] == 1 else f"{base}-{used_names[key]}"
            folder = folder_of.get(it.uid) or output_dir
            dest = os.path.join(folder, final + ".pdf")

            # ① 用户手动移动/改名过 → 认领既有文件（尊重用户的命名）
            if old_final and not os.path.isfile(old_final) \
                    and os.path.isfile(it.pdf_path):
                found = _find_moved_file(output_dir, old_final, it.pdf_path)
                if found and os.path.abspath(found) != os.path.abspath(dest):
                    it.final_path = found
                    manifest[it.uid] = found
                    final_paths.add(os.path.abspath(found))
                    stats["adopted"] += 1
                    stats["ok"] += 1
                    continue
                if found and os.path.abspath(found) == os.path.abspath(dest):
                    old_final = found

            # ② 旧输出文件与目标不同 → 删除自己的旧产物（仅限输出目录内）
            if old_final and os.path.isfile(old_final) \
                    and os.path.abspath(old_final) != os.path.abspath(dest):
                _safe_remove(old_final, output_dir, protected)

            # ③ 输出（copyfile 覆盖写：目标缺失=自愈重建，模板/分组变了=就地更新）
            if os.path.abspath(dest) != os.path.abspath(it.pdf_path):
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copyfile(it.pdf_path, dest)
            it.final_path = dest
            manifest[it.uid] = dest
            final_paths.add(os.path.abspath(dest))
            stats["ok"] += 1
        except Exception:
            stats["fail"] += 1

    # ④ 只清理自己生成、且已不属于任何 item 的文件（仅输出目录内、绝不删源文件）
    for uid, path in list(manifest.items()):
        if os.path.abspath(path) not in final_paths and os.path.isfile(path):
            if _safe_remove(path, output_dir, protected):
                stats["cleaned"] += 1
        if os.path.abspath(path) not in final_paths:
            manifest.pop(uid)
    save_manifest(output_dir, manifest)
    return stats

def rename_sources(items: list[InvoiceItem], template: str) -> dict:
    """一键命名（直接改源文件）：按模板把每张票据的原始文件就地重命名
    （同目录、保留原扩展名）。成功后同步更新 source_path 与 uid，并修正
    配对引用（paired_uid / pins 由调用方用 uid_map 同步）。

    返回 {"renamed", "unchanged", "failed", "locked": [被占用文件名],
          "errors": [出错描述], "uid_map": {旧uid: 新uid}}"""
    from ..models import uid_for

    stats = {"renamed": 0, "unchanged": 0, "failed": 0,
             "locked": [], "errors": [], "uid_map": {}}
    used: dict = {}
    for it in items:
        if not it.source_path or not os.path.isfile(it.source_path):
            continue
        d = os.path.dirname(it.source_path)
        ext = os.path.splitext(it.source_path)[1].lower() or ".pdf"
        base = build_name(it, template)
        key = (d.lower(), (base + ext).lower())
        used[key] = used.get(key, 0) + 1
        suffix = used[key]
        new_path = os.path.join(d, f"{base}{ext}" if suffix == 1 else f"{base}-{suffix}{ext}")
        old_abs = os.path.normcase(os.path.abspath(it.source_path))
        # 目标已存在（非本文件）时避让序号
        while (os.path.exists(new_path)
               and os.path.normcase(os.path.abspath(new_path)) != old_abs):
            suffix += 1
            new_path = os.path.join(d, f"{base}-{suffix}{ext}")
        if os.path.normcase(os.path.abspath(new_path)) == old_abs:
            stats["unchanged"] += 1
            continue
        old_path = it.source_path
        try:
            os.rename(old_path, new_path)
        except PermissionError:
            stats["failed"] += 1
            stats["locked"].append(os.path.basename(old_path))
            continue
        except OSError as e:
            stats["failed"] += 1
            stats["errors"].append(f"{os.path.basename(old_path)}: {e}")
            continue
        old_uid = it.uid
        it.source_path = new_path
        new_uid = uid_for(new_path)
        if new_uid != old_uid:
            it.uid = new_uid
            stats["uid_map"][old_uid] = new_uid
            for other in items:
                if other.paired_uid == old_uid:
                    other.paired_uid = new_uid
        stats["renamed"] += 1
    return stats
