# -*- coding: utf-8 -*-
"""自动更新：检查 → 后台下载校验 → 退出后替换文件重启。

更新源：GitHub Releases 的 latest.json（releases/latest/download/latest.json，
不受 API 限流）。应用运行中无法替换自身 exe，所以由 PowerShell 脚本在
本进程退出后完成 解压→备份→替换→回滚保护→重启。
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import urllib.request

from ..config import APP_NAME, APP_VERSION

LATEST_URL = ("https://github.com/Huangbo3774/panyuan-invoice-printer"
              "/releases/latest/download/latest.json")


def _base_dir() -> str:
    d = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                     "PanyuanInvoicePrinter")
    os.makedirs(d, exist_ok=True)
    return d


def _ver(v: str) -> tuple:
    """'1.10.0' → (1,10,0)：必须按数字逐段比较（字符串比较 1.10<1.9 会判错）"""
    return tuple(int("".join(c for c in x if c.isdigit()) or 0)
                 for x in v.strip().lstrip("vV").split("."))[:3]


def is_newer(remote: str, local: str = APP_VERSION) -> bool:
    return _ver(remote) > _ver(local)


def check_latest(timeout: float = 8.0) -> dict | None:
    """检查更新；有新版返回 meta（version/url/sha256/size/notes），否则/失败 None"""
    try:
        req = urllib.request.Request(
            LATEST_URL, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            meta = json.loads(r.read().decode("utf-8"))
        if meta.get("version") and meta.get("url") and is_newer(meta["version"]):
            return meta
        return None
    except Exception:
        return None


def download(meta: dict, progress=None) -> str:
    """后台下载安装包并校验大小与 sha256；成功后写 pending_update 标记"""
    d = os.path.join(_base_dir(), "updates")
    os.makedirs(d, exist_ok=True)
    target = os.path.join(d, f"panjuan-v{meta['version']}.zip")
    req = urllib.request.Request(
        meta["url"], headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    total, done, h = int(meta.get("size") or 0), 0, hashlib.sha256()
    part = target + ".part"
    with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total or done)
    if total and done != total:
        try:
            os.remove(part)
        except OSError:
            pass
        raise IOError(f"下载不完整：{done}/{total} 字节")
    if meta.get("sha256") and h.hexdigest().lower() != meta["sha256"].lower():
        try:
            os.remove(part)
        except OSError:
            pass
        raise IOError("安装包校验失败（sha256 不一致），请重试")
    os.replace(part, target)
    with open(os.path.join(_base_dir(), "pending_update.json"), "w",
              encoding="utf-8") as f:
        json.dump({"version": meta["version"], "zip": target,
                   "notes": meta.get("notes", "")}, f, ensure_ascii=False)
    return target


def pending_update() -> dict | None:
    """是否有已下载待安装的更新"""
    try:
        with open(os.path.join(_base_dir(), "pending_update.json"),
                  encoding="utf-8") as f:
            p = json.load(f)
        return p if os.path.isfile(p.get("zip", "")) else None
    except Exception:
        return None


def clear_pending() -> None:
    try:
        os.remove(os.path.join(_base_dir(), "pending_update.json"))
    except OSError:
        pass


_PS1 = r'''
param([int]$WaitPid, [string]$Zip, [string]$Target, [string]$Exe)
Wait-Process -Id $WaitPid -Timeout 60 -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 600
$parent = Split-Path -Parent $Target
$leaf = Split-Path -Leaf $Target
$stamp = Get-Date -Format 'yyyyMMddHHmmss'
$backup = Join-Path $parent "$leaf.old-$stamp"
$staging = Join-Path $parent "$leaf.new-$stamp"
Add-Type -AssemblyName System.IO.Compression.FileSystem
$ok = $false
try {
    [System.IO.Compression.ZipFile]::ExtractToDirectory($Zip, $staging)
    Move-Item -LiteralPath $Target -Destination $backup -ErrorAction Stop
    try {
        Move-Item -LiteralPath $staging -Destination $Target -ErrorAction Stop
        $ok = $true
    } catch {
        Move-Item -LiteralPath $backup -Destination $Target -ErrorAction SilentlyContinue
        throw
    }
} catch {
    ("$(Get-Date -Format s) 更新失败: " + $_.Exception.Message) |
        Out-File -Append -Encoding utf8 (Join-Path $parent 'update-error.log')
} finally {
    if ($ok) {
        foreach ($f in @('config.json', 'errors.log')) {
            $old = Join-Path $backup $f
            if (Test-Path $old) { Copy-Item $old (Join-Path $Target $f) -Force }
        }
        Remove-Item -LiteralPath $backup -Recurse -Force -ErrorAction SilentlyContinue
    } else {
        Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
    }
    Remove-Item -LiteralPath $Zip -Force -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $Exe) { Start-Process -FilePath $Exe }
}
'''


def apply_update(zip_path: str) -> bool:
    """启动独立 PowerShell：等本进程退出 → 解压 → 替换目录 → 重启；失败自动回滚。
    仅冻结版（exe）有效；源码运行返回 False。"""
    if not getattr(sys, "frozen", False):
        return False
    exe = os.path.abspath(sys.executable)
    ps1 = os.path.join(_base_dir(), "apply_update.ps1")
    with open(ps1, "w", encoding="utf-8-sig") as f:
        f.write(_PS1)
    flags = (getattr(subprocess, "CREATE_NO_WINDOW", 0)
             | getattr(subprocess, "DETACHED_PROCESS", 0))
    subprocess.Popen(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1,
         "-WaitPid", str(os.getpid()), "-Zip", zip_path,
         "-Target", os.path.dirname(exe), "-Exe", exe],
        creationflags=flags, close_fds=True)
    return True
