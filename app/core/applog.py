# -*- coding: utf-8 -*-
"""错误收集：任何未捕获异常 → 写 errors.log + 弹出可见的错误框。
杜绝“点了没反应”：出错必被看见。"""
from __future__ import annotations

import os
import sys
import traceback


def _log_path() -> str:
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "errors.log")


def log_error(exc_text: str) -> str:
    """追加写入错误日志，返回日志路径"""
    import time
    try:
        with open(_log_path(), "a", encoding="utf-8") as f:
            f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n{exc_text}\n")
    except OSError:
        pass
    return _log_path()


def format_exception(e: BaseException) -> str:
    return "".join(traceback.format_exception(type(e), e, e.__traceback__))


def show_error(parent, context: str, e: BaseException) -> None:
    """弹错误框（绝不静默）并写日志"""
    from PySide6.QtWidgets import QMessageBox
    detail = format_exception(e)
    path = log_error(detail)
    QMessageBox.critical(
        parent, "操作出错",
        f"{context}时出错：\n{type(e).__name__}: {e}\n\n"
        f"详细原因已记录到：\n{path}\n可把该文件发给维护者排查。")


def install_excepthook() -> None:
    """全局兜底：Qt 槽函数里未捕获的异常也能弹出提示"""
    def hook(t, v, tb):
        text = "".join(traceback.format_exception(t, v, tb))
        log_error(text)
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            if QApplication.instance() is not None:
                QMessageBox.critical(
                    None, "发生错误",
                    f"{t.__name__}: {v}\n\n详细信息已记录到 errors.log")
        except Exception:
            pass
    sys.excepthook = hook
