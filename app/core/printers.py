# -*- coding: utf-8 -*-
"""打印机管理：枚举 / 连接共享打印机 / 局域网发现 / 默认打印机"""
from __future__ import annotations

import re
import subprocess

import win32print

PRINTER_ENUM_LOCAL = win32print.PRINTER_ENUM_LOCAL
PRINTER_ENUM_CONNECTIONS = win32print.PRINTER_ENUM_CONNECTIONS

_NO_WINDOW = 0x08000000   # CREATE_NO_WINDOW：调用控制台命令（net/sc）绝不弹黑框


def _run_hidden(cmd: list[str], timeout: int = 15) -> subprocess.CompletedProcess:
    """静默执行控制台命令：不弹黑框、GBK 解码、超时保护"""
    return subprocess.run(cmd, capture_output=True, timeout=timeout,
                          text=True, encoding="gbk", errors="ignore",
                          creationflags=_NO_WINDOW)


# 虚拟打印机识别（Print to PDF / XPS / 传真 / OneNote 等：不算"真实物理打印机"）
_VIRTUAL_NAME_KEYS = ("pdf", "xps", "onenote", "fax", "传真", "虚拟", "virtual", "发送到")
_VIRTUAL_PORT_KEYS = ("portprompt", "pdf", "xps", "nul:")


def is_virtual_printer(p: dict) -> bool:
    name = (p.get("name") or "").lower()
    port = (p.get("port") or "").lower()
    if any(k in name for k in _VIRTUAL_NAME_KEYS):
        return True
    if any(k in port for k in _VIRTUAL_PORT_KEYS):
        return True
    return False


def real_printers(plist: list[dict]) -> list[dict]:
    """过滤出真实物理打印机（USB/网络共享/IP 端口）"""
    return [p for p in plist if not is_virtual_printer(p)]


def pick_printer(plist: list[dict], remembered: str = "") -> str | None:
    """自动选打印机，避免反复手选：
    ① 上次用过的打印机还在 → 直接用（用户主动选过 PDF 等虚拟机也尊重）；
    ② 唯一一台真实物理打印机 → 直接用；
    ③ 其余情况返回 None（需要弹选择框）。"""
    names = {p.get("name") for p in plist}
    if remembered and remembered in names:
        return remembered
    real = real_printers(plist)
    if len(real) == 1:
        return real[0]["name"]
    return None


def spooler_status() -> str:
    """返回 running / stopped / disabled —— 打印后台服务状态"""
    try:
        out = _run_hidden(["sc", "query", "Spooler"]).stdout
        running = "RUNNING" in out
        cfg = _run_hidden(["sc", "qc", "Spooler"]).stdout
        disabled = "DISABLED" in cfg
        if running:
            return "running"
        return "disabled" if disabled else "stopped"
    except Exception:
        return "unknown"


def enable_spooler_elevated() -> None:
    """（旧接口，保留兼容）以管理员权限启用并启动打印服务"""
    import ctypes
    ctypes.windll.shell32.ShellExecuteW(
        None, "runas", "cmd",
        "/c sc config Spooler start= auto & sc start Spooler",
        None, 0)


def _sc(*args, timeout: int = 15):
    return _run_hidden(["sc", *args], timeout=timeout)


def ensure_spooler(progress=None) -> tuple[bool, str]:
    """确保打印服务运行（一键启用）。阻塞执行，请在后台线程调用。

    流程：① 已运行直接返回 → ② 尝试直接启动（本进程有权限时即成功，
    无弹窗）→ ③ 弹 UAC 请求管理员（设为开机自动 + 立即启动）→ ④ 轮询
    等待用户授权生效（最多 120 秒）。返回 (是否运行, 结果说明)。"""
    import ctypes
    import time
    progress = progress or (lambda m: None)

    if spooler_status() == "running":
        return True, "打印服务已在运行"

    # ① 直接尝试启动（服务只是停止、且当前进程有权限时无需弹窗）
    progress("正在尝试直接启动打印服务……")
    try:
        _sc("start", "Spooler")
        _sc("config", "Spooler", "start=", "auto")
    except Exception:
        pass
    if spooler_status() == "running":
        return True, "打印服务已启动，并设为开机自动"

    # ② 请求管理员权限（屏幕会弹出系统授权框）
    progress("正在请求管理员权限——请在屏幕弹出的系统窗口中点【是】……")
    try:
        ret = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", "cmd",
            "/c sc config Spooler start= auto & sc start Spooler",
            None, 0)
    except Exception as e:
        return False, f"无法请求管理员权限：{e}"
    if ret <= 32:
        return False, ("没有完成授权（UAC 被取消或系统策略限制）。"
                       "请再点一次，授权弹窗出现时点【是】；若始终不弹窗，"
                       "请用「图文启用指引」里的命令行方法。")

    # ③ 轮询等待授权与服务启动生效
    progress("等待授权生效……（授权弹窗出现时请点【是】）")
    for _ in range(60):
        time.sleep(2)
        if spooler_status() == "running":
            return True, "打印服务已启用并运行（已设为开机自动）"
    return False, ("等待超时：未检测到服务运行。常见原因：授权弹窗没点【是】"
                   "或被安全软件拦截。请重试一次，或用「图文启用指引」手动启用。")


def list_printers() -> list[dict]:
    """本机 + 已连接的网络打印机，附带状态信息"""
    default = win32print.GetDefaultPrinter()
    out = []
    seen = set()
    for flags, name, desc, port in win32print.EnumPrinters(
            PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS):
        if name in seen:
            continue
        seen.add(name)
        info = {"name": name, "port": port, "default": name == default,
                "status": "就绪", "location": "", "jobs": 0, "shared": False,
                "network": name.startswith("\\\\")}
        try:
            h = win32print.OpenPrinter(name)
            try:
                pr = win32print.GetPrinter(h, 2)
                info["location"] = pr.get("pLocation") or ""
                info["jobs"] = pr.get("cJobs", 0)
                info["shared"] = bool(pr.get("Attributes", 0) & 0x8)  # PRINTER_ATTRIBUTE_SHARED
                st = pr.get("Status", 0)
                info["status"] = _status_text(st, pr.get("pPortName") or port)
                if not info["port"] or info["port"] == "":
                    info["port"] = pr.get("pPortName") or port
            finally:
                win32print.ClosePrinter(h)
        except Exception:
            pass
        out.append(info)
    return out


def _status_text(st: int, port: str) -> str:
    mapping = {0x1: "暂停", 0x2: "错误", 0x4: "正在删除", 0x8: "卡纸",
               0x10: "打印中", 0x20: "脱机", 0x40: "在线", 0x80: "纸张不足"}
    parts = [t for bit, t in mapping.items() if st & bit]
    if parts:
        return "、".join(parts)
    if port.upper().startswith(("USB", "LPT", "COM")):
        return "就绪(本地)"
    if "PDF" in port.upper() or "PORTPROMPT" in port.upper():
        return "虚拟打印机"
    return "就绪"


def set_default(name: str) -> None:
    win32print.SetDefaultPrinter(name)


def connect_share(unc: str) -> str:
    """连接 \\\\电脑\\打印机 共享打印机，返回错误信息（空为成功）"""
    unc = unc.strip()
    if not unc.startswith("\\\\"):
        return "路径格式应为 \\\\计算机名\\打印机名"
    try:
        win32print.AddPrinterConnection(unc)
        return ""
    except Exception as e:
        return f"连接失败：{e}"


def discover_network_printers(timeout_each: int = 4) -> list[str]:
    """net view 扫描局域网共享打印机，返回 ['\\\\PC\\\\Printer', ...]（全程无黑框）"""
    out = []
    try:
        pcs = _run_hidden(["net", "view"], timeout=15).stdout
        names = []
        for line in pcs.splitlines():
            line = line.strip()
            if line.startswith("\\\\"):
                names.append(line.split()[0])
        for pc in names[:30]:  # 最多扫 30 台避免过慢
            try:
                r = _run_hidden(["net", "view", pc, "/all"],
                                timeout=timeout_each).stdout
                for line in r.splitlines():
                    # 共享资源行：名称 + 类型(打印/Print) + 备注
                    m = re.match(r"^(\\\\?[\w\-. ]+?)\s{2,}(打印|Print)", line.strip())
                    if m:
                        share = m.group(1)
                        share = share.lstrip("\\")
                        out.append(f"{pc}\\{share}")
            except subprocess.TimeoutExpired:
                continue
    except Exception:
        pass
    return out


import re  # noqa: E402  (discover_network_printers 使用)
