# -*- coding: utf-8 -*-
"""在线更新交互流程：询问 → 下载进度 → 重启提示（关于页与启动检查共用）"""
from __future__ import annotations

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

from ..core import updater
from ..config import APP_NAME, APP_VERSION


class UpdateCheckThread(QThread):
    """后台检查更新（不阻塞界面）"""
    found = Signal(object)          # meta dict 或 None

    def run(self):
        try:
            self.found.emit(updater.check_latest())
        except Exception:
            self.found.emit(None)


def prompt_and_download(parent, meta: dict, allow_skip: bool = False):
    """弹窗询问是否下载更新并下载。
    返回 ("downloaded", zip_path) / ("skip", None) / ("later", None)"""
    box = QMessageBox(parent)
    box.setWindowTitle("发现新版本")
    box.setText(f"发现新版本 v{meta.get('version')}（当前 v{APP_VERSION}）\n\n"
                f"{meta.get('notes') or '（无更新说明）'}\n\n"
                "下载完成后，关闭软件时会自动更新并重启。")
    b_go = box.addButton("立即下载", QMessageBox.ButtonRole.AcceptRole)
    b_skip = box.addButton("跳过此版本", QMessageBox.ButtonRole.DestructiveRole) if allow_skip else None
    box.addButton("以后再说", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    clicked = box.clickedButton()
    if clicked is b_go:
        pass
    elif b_skip is not None and clicked is b_skip:
        return "skip", None
    else:
        return "later", None

    pd = QProgressDialog("正在下载更新……", "", 0, 100, parent)
    pd.setWindowTitle(f"下载 {APP_NAME} v{meta.get('version')}")
    pd.setCancelButton(None)
    pd.setWindowModality(Qt.WindowModality.WindowModal)
    pd.setMinimumDuration(0)
    pd.show()

    def _prog(done, total):
        pd.setValue(int(done * 100 / total) if total else 0)
        QApplication.processEvents()

    try:
        zip_path = updater.download(meta, progress=_prog)
    except Exception as e:
        pd.close()
        QMessageBox.warning(parent, "下载失败",
                            f"更新下载失败：{e}\n\n请检查网络后重试（也可到 GitHub Releases 手动下载）。")
        return "later", None
    pd.setValue(100)
    pd.close()
    return "downloaded", zip_path


def prompt_restart(parent, zip_path: str, meta: dict) -> bool:
    """下载完成后的提示：立即重启更新 或 关闭时自动更新。
    返回 True 表示用户选择立即重启（调用方随后退出应用）。"""
    box = QMessageBox(parent)
    box.setWindowTitle("更新已就绪")
    box.setText(f"新版本 v{meta.get('version')} 已下载完成。\n\n"
                "· 点「立即重启更新」马上安装并重启\n"
                "· 或直接关闭主窗口，退出时自动完成更新")
    b_now = box.addButton("立即重启更新", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("稍后（退出时自动更新）", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    if box.clickedButton() is b_now:
        updater.apply_update(zip_path)
        return True
    return False
