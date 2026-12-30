# -*- coding: utf-8 -*-
"""关于我们：作者联系方式与定制开发说明"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout)

from ..config import APP_NAME, APP_VERSION

AUTHOR = "白马河"
EMAIL = "562163514@qq.com"
ADDRESS = "陕西西咸新区磐远数智科技事务所"


def _asset(name: str):
    """定位 assets/ 资源（源码与冻结包均可）"""
    import os
    import sys
    here = os.path.dirname(os.path.abspath(__file__))
    bases = [here, os.path.dirname(os.path.dirname(here))]
    if getattr(sys, "frozen", False):
        bases.append(os.path.dirname(sys.executable))
    for b in bases:
        p = os.path.join(b, "assets", name)
        if os.path.isfile(p):
            return p
    return ""


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"关于 {APP_NAME}")
        self.setFixedWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 20)
        lay.setSpacing(10)

        logo_path = _asset("icon_128.png")
        logo = QLabel()
        if logo_path:
            from PySide6.QtGui import QPixmap as _QPixmap
            logo.setPixmap(_QPixmap(logo_path).scaled(
                64, 64, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        head = QHBoxLayout()
        head.addWidget(logo)
        head.addSpacing(12)
        title_box = QVBoxLayout()
        t1 = QLabel(APP_NAME)
        t1.setProperty("class", "title")
        t2 = QLabel(f"版本 {APP_VERSION} · 完全离线运行")
        t2.setProperty("class", "dim")
        title_box.addWidget(t1)
        title_box.addWidget(t2)
        head.addLayout(title_box)
        head.addStretch(1)
        lay.addLayout(head)

        line = QLabel("─" * 46)
        line.setProperty("class", "dim")
        lay.addWidget(line)

        def info(label, value, extra_btn=None):
            row = QHBoxLayout()
            k = QLabel(label)
            k.setProperty("class", "dim")
            k.setFixedWidth(52)
            v = QLabel(value)
            v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            row.addWidget(k)
            row.addWidget(v, 1)
            if extra_btn is not None:
                row.addWidget(extra_btn)
            lay.addLayout(row)

        b_copy = QPushButton("复制邮箱")
        b_copy.clicked.connect(self._copy_email)
        info("作者：", AUTHOR)
        info("邮箱：", EMAIL, b_copy)
        info("地址：", ADDRESS)
        self.b_copy = b_copy

        tip = QLabel("如需功能定制、批量部署、问题反馈或合作开发，欢迎邮件联系（附上截图和"
                     "软件目录下的 errors.log 更容易定位问题）。")
        tip.setProperty("class", "dim")
        tip.setWordWrap(True)
        lay.addWidget(tip)

        bar = QHBoxLayout()
        self.b_upd = QPushButton("检查更新")
        self.b_upd.setToolTip("从 GitHub Releases 检查是否有新版本（只读版本号，不上传任何数据，可在设置中关闭）")
        self.b_upd.clicked.connect(self._check_update)
        bar.addWidget(self.b_upd)
        bar.addStretch(1)
        b_mail = QPushButton("发送邮件")
        b_mail.setProperty("class", "primary")
        b_mail.clicked.connect(self._send_mail)
        b_ok = QPushButton("关闭")
        b_ok.clicked.connect(self.accept)
        bar.addWidget(b_mail)
        bar.addWidget(b_ok)
        lay.addLayout(bar)

    def _copy_email(self):
        QApplication.clipboard().setText(EMAIL)
        old = self.b_copy.text()
        self.b_copy.setText("√ 已复制")
        QTimer.singleShot(1600, lambda: self.b_copy.setText(old))

    def _check_update(self):
        from PySide6.QtWidgets import QApplication, QMessageBox
        from ..core import updater
        from .update_flow import prompt_and_download, prompt_restart
        self.b_upd.setEnabled(False)
        self.b_upd.setText("正在检查更新……")
        QApplication.processEvents()
        try:
            meta = updater.check_latest()
        finally:
            self.b_upd.setEnabled(True)
            self.b_upd.setText("检查更新")
        if not meta:
            QMessageBox.information(self, "检查更新",
                                    f"当前已是最新版本 v{APP_VERSION}。")
            return
        action, zip_path = prompt_and_download(self, meta, allow_skip=False)
        if action != "downloaded" or not zip_path:
            return
        if prompt_restart(self, zip_path, meta):
            QApplication.quit()

    def _send_mail(self):
        from PySide6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl(f"mailto:{EMAIL}?subject={APP_NAME}功能需求咨询"))
