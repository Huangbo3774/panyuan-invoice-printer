# -*- coding: utf-8 -*-
"""邮箱收取：设置对话框 + 后台收取线程（QQ/163/126/自定义 IMAP）"""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QThread, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QSpinBox, QVBoxLayout)

from ..config import Config
from ..core import mailbox


class MailTestThread(QThread):
    """测试连接并列出文件夹（不阻塞界面）"""
    found = Signal(object)
    failed = Signal(str)

    def __init__(self, address, auth, provider, host, port, parent=None):
        super().__init__(parent)
        self.address, self.auth = address, auth
        self.provider, self.host, self.port = provider, host, port

    def run(self):
        try:
            self.found.emit(mailbox.test_connection(
                self.address, self.auth, self.provider, self.host, self.port))
        except Exception as e:
            self.failed.emit(mailbox.friendly_error(e))


class MailFetchThread(QThread):
    """后台收取附件；支持取消"""
    progress = Signal(int, int, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, cfg: Config, download_dir: str, index_path: str,
                 parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.download_dir = download_dir
        self.index_path = index_path
        self._stop = threading.Event()

    def cancel(self):
        self._stop.set()

    def run(self):
        conn = None
        try:
            conn = mailbox.connect_from_cfg(self.cfg)
            result = mailbox.fetch_attachments(
                conn,
                address=self.cfg.get("mail_address", ""),
                folder=self.cfg.get("mail_folder") or "INBOX",
                days=int(self.cfg.get("mail_days") or 90),
                download_dir=self.download_dir,
                index_path=self.index_path,
                progress=lambda i, n, m: self.progress.emit(i, n, m),
                cancel=self._stop.is_set)
            self.done.emit(result)
        except Exception as e:
            self.failed.emit(mailbox.friendly_error(e))
        finally:
            if conn is not None:
                try:
                    conn.logout()
                except Exception:
                    pass


class MailDialog(QDialog):
    """邮箱设置：地址 / 授权码 / 文件夹 / 存放位置 / 启动自动收"""

    def __init__(self, cfg: Config, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.folders: list[str] = []
        self._test_thread = None
        self.setWindowTitle("邮箱收取设置")
        self.resize(640, 520)
        self._build_ui()

    # ------------------------------------------------------------ UI
    def _build_ui(self):
        lay = QVBoxLayout(self)
        title = QLabel("从邮箱收取发票（只读，不改已读、不删邮件）")
        title.setProperty("class", "title")
        lay.addWidget(title)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.cmb_provider = QComboBox()
        for key, info in mailbox.PROVIDERS.items():
            self.cmb_provider.addItem(info["label"], key)
        self.cmb_provider.currentIndexChanged.connect(self._provider_changed)
        form.addRow("邮箱服务商", self.cmb_provider)

        self.edit_addr = QLineEdit()
        self.edit_addr.setPlaceholderText("例如 562163514@qq.com")
        form.addRow("邮箱地址", self.edit_addr)

        h_auth = QHBoxLayout()
        self.edit_auth = QLineEdit()
        self.edit_auth.setEchoMode(QLineEdit.EchoMode.Password)
        h_auth.addWidget(self.edit_auth, 1)
        self.chk_show = QCheckBox("显示")
        self.chk_show.toggled.connect(
            lambda on: self.edit_auth.setEchoMode(
                QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        h_auth.addWidget(self.chk_show)
        btn_help = QPushButton("如何获取？")
        btn_help.clicked.connect(self._show_help)
        h_auth.addWidget(btn_help)
        form.addRow("授权码", h_auth)

        h_srv = QHBoxLayout()
        self.edit_host = QLineEdit()
        self.spin_port = QSpinBox()
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(993)
        h_srv.addWidget(self.edit_host, 1)
        h_srv.addWidget(QLabel("端口"))
        h_srv.addWidget(self.spin_port)
        form.addRow("IMAP 服务器", h_srv)

        h_folder = QHBoxLayout()
        self.cmb_folder = QComboBox()
        self.cmb_folder.addItem("INBOX（收件箱）", "INBOX")
        h_folder.addWidget(self.cmb_folder, 1)
        self.btn_refresh = QPushButton("测试连接 / 刷新文件夹")
        self.btn_refresh.clicked.connect(self._test)
        h_folder.addWidget(self.btn_refresh)
        form.addRow("收取文件夹", h_folder)

        self.spin_days = QSpinBox()
        self.spin_days.setRange(1, 3650)
        self.spin_days.setValue(90)
        self.spin_days.setSuffix(" 天")
        self.spin_days.setToolTip("第一次收取从多少天前开始；之后自动只收新邮件")
        form.addRow("首次收取范围", self.spin_days)

        h_dir = QHBoxLayout()
        self.edit_dir = QLineEdit()
        h_dir.addWidget(self.edit_dir, 1)
        btn_dir = QPushButton("浏览…")
        btn_dir.clicked.connect(self._pick_dir)
        h_dir.addWidget(btn_dir)
        form.addRow("发票存放位置", h_dir)

        self.chk_auto = QCheckBox("每次启动自动收取（后台静默，只在状态栏提示结果）")
        form.addRow("", self.chk_auto)

        lay.addLayout(form)

        note = QLabel("只读取附件，不改邮件已读状态、不删除邮件；授权码用 Windows "
                      "DPAPI 加密后仅保存在本机。收下来的压缩包会自动解压。")
        note.setWordWrap(True)
        note.setProperty("class", "dim")
        lay.addWidget(note)

        self.test_label = QLabel("")
        self.test_label.setProperty("class", "dim")
        self.test_label.setWordWrap(True)
        lay.addWidget(self.test_label)
        lay.addStretch(1)

        hb = QHBoxLayout()
        self.btn_test = QPushButton("测试连接")
        self.btn_test.clicked.connect(self._test)
        hb.addWidget(self.btn_test)
        hb.addStretch(1)
        self.btn_save = QPushButton("保存")
        self.btn_save.setProperty("class", "primary")
        self.btn_save.clicked.connect(self._save)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.clicked.connect(self.reject)
        hb.addWidget(self.btn_save)
        hb.addWidget(self.btn_cancel)
        lay.addLayout(hb)

        self._load_cfg()

    def _load_cfg(self):
        provider = self.cfg.get("mail_provider") or "qq"
        idx = self.cmb_provider.findData(provider)
        self.cmb_provider.setCurrentIndex(max(0, idx))
        self.edit_addr.setText(self.cfg.get("mail_address", ""))
        if self.cfg.get("mail_auth_enc"):
            self.edit_auth.setPlaceholderText("已保存授权码（留空表示不修改）")
        else:
            self.edit_auth.setPlaceholderText("QQ 邮箱的 16 位授权码（不是 QQ 密码）")
        host = self.cfg.get("mail_server") or ""
        if not host:
            host = mailbox.PROVIDERS.get(provider, {}).get("host", "")
        self.edit_host.setText(host)
        self.spin_port.setValue(int(self.cfg.get("mail_port") or 993))
        self.spin_days.setValue(int(self.cfg.get("mail_days") or 90))
        self.edit_dir.setText(self.cfg.get("mail_download_dir")
                              or mailbox.default_download_dir())
        self.chk_auto.setChecked(bool(self.cfg.get("mail_auto_fetch", False)))
        self._ensure_folder(self.cfg.get("mail_folder") or "INBOX")
        self._provider_changed()

    def _provider_changed(self):
        key = self.cmb_provider.currentData()
        custom = key == "custom"
        if not custom:
            info = mailbox.PROVIDERS[key]
            self.edit_host.setText(info["host"])
            self.spin_port.setValue(info["port"])
        self.edit_host.setEnabled(custom)
        self.spin_port.setEnabled(custom)

    def _ensure_folder(self, name: str):
        name = name or "INBOX"
        for i in range(self.cmb_folder.count()):
            if self.cmb_folder.itemData(i) == name:
                self.cmb_folder.setCurrentIndex(i)
                return
        label = "INBOX（收件箱）" if name.upper() == "INBOX" else name
        self.cmb_folder.addItem(label, name)
        self.cmb_folder.setCurrentIndex(self.cmb_folder.count() - 1)

    def _pick_dir(self):
        d = QFileDialog.getExistingDirectory(
            self, "选择发票存放位置", self.edit_dir.text() or "")
        if d:
            self.edit_dir.setText(d)

    def _auth_value(self) -> str:
        code = self.edit_auth.text().strip()
        if code:
            return code
        try:
            return mailbox.decrypt_auth(self.cfg.get("mail_auth_enc") or "")
        except Exception:
            return ""

    def _validate(self) -> bool:
        addr = self.edit_addr.text().strip()
        if "@" not in addr:
            QMessageBox.warning(self, "请检查", "请填写正确的邮箱地址。")
            return False
        if not self._auth_value():
            QMessageBox.warning(self, "请检查",
                                "请填写授权码。QQ 邮箱请使用「授权码」，不是 QQ 密码。")
            return False
        if self.cmb_provider.currentData() == "custom" and not self.edit_host.text().strip():
            QMessageBox.warning(self, "请检查", "请填写 IMAP 服务器地址。")
            return False
        return True

    # ------------------------------------------------------------ 测试连接
    def _test(self):
        if not self._validate():
            return
        if self._test_thread and self._test_thread.isRunning():
            return
        self.btn_test.setEnabled(False)
        self.btn_refresh.setEnabled(False)
        self.btn_save.setEnabled(False)
        self.btn_cancel.setEnabled(False)
        self.btn_test.setText("连接中…")
        self.test_label.setText("正在连接邮箱服务器…")
        self._test_thread = MailTestThread(
            self.edit_addr.text().strip(), self._auth_value(),
            self.cmb_provider.currentData(), self.edit_host.text().strip(),
            self.spin_port.value(), parent=self)
        self._test_thread.found.connect(self._on_test_found)
        self._test_thread.failed.connect(self._on_test_failed)
        self._test_thread.finished.connect(self._restore_test_btn)
        self._test_thread.start()

    def _restore_test_btn(self):
        self.btn_test.setEnabled(True)
        self.btn_refresh.setEnabled(True)
        self.btn_save.setEnabled(True)
        self.btn_cancel.setEnabled(True)
        self.btn_test.setText("测试连接")

    def _on_test_found(self, folders):
        self.folders = list(folders or [])
        current = self.cmb_folder.currentData() or "INBOX"
        self.cmb_folder.clear()
        self.cmb_folder.addItem("INBOX（收件箱）", "INBOX")
        for name in self.folders:
            if name.upper() == "INBOX":
                continue
            self.cmb_folder.addItem(name, name)
        self._ensure_folder(current)
        self.test_label.setText(
            f"连接成功，共 {len(self.folders)} 个文件夹。可只选一个「发票」文件夹，"
            "收取更快，也不翻私人邮件。")

    def _on_test_failed(self, err):
        self.test_label.setText("连接失败：" + err)
        QMessageBox.critical(self, "连接失败", err)

    # ------------------------------------------------------------ 保存
    def _save(self):
        if not self._validate():
            return
        provider = self.cmb_provider.currentData()
        folder = self.cmb_folder.currentData() or "INBOX"
        download_dir = (self.edit_dir.text().strip()
                        or mailbox.default_download_dir())
        try:
            os.makedirs(download_dir, exist_ok=True)
        except OSError as e:
            QMessageBox.warning(self, "存放位置不可用",
                                f"无法创建目录：{download_dir}\n{e}")
            return
        code = self.edit_auth.text().strip()
        try:
            token = mailbox.encrypt_auth(code) if code else self.cfg.get(
                "mail_auth_enc", "")
        except Exception as e:
            QMessageBox.critical(self, "授权码保存失败",
                                 f"无法加密授权码：{e}")
            return
        self.cfg.set("mail_provider", provider)
        self.cfg.set("mail_address", self.edit_addr.text().strip())
        self.cfg.set("mail_auth_enc", token)
        self.cfg.set("mail_server", self.edit_host.text().strip())
        self.cfg.set("mail_port", self.spin_port.value())
        self.cfg.set("mail_folder", folder)
        self.cfg.set("mail_days", self.spin_days.value())
        self.cfg.set("mail_download_dir", download_dir)
        self.cfg.set("mail_auto_fetch", self.chk_auto.isChecked())
        self.cfg.save()
        self.accept()

    def _show_help(self):
        box = QMessageBox(self)
        box.setWindowTitle("如何获取 QQ 邮箱授权码")
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(
            "<b>QQ 邮箱授权码获取步骤</b><br><br>"
            "1. 电脑浏览器打开 <b>mail.qq.com</b> 并登录<br>"
            "2. 左上角「设置」→「账号」<br>"
            "3. 找到「POP3/IMAP/SMTP/Exchange/CardDAV/CalDAV 服务」<br>"
            "4. 开启「IMAP/SMTP 服务」，按提示完成短信验证<br>"
            "5. 页面会生成 <b>16 位授权码</b>，把它填到本软件<br><br>"
            "<b>注意：</b>授权码不是 QQ 密码；可随时在邮箱后台关闭服务或重置授权码。<br>"
            "想收得更快：在 QQ 邮箱「设置→收信规则」里新建规则，"
            "主题含「发票/行程单/电子票据」的邮件自动移到「发票」文件夹，"
            "本软件只读这个文件夹即可。")
        b_open = box.addButton("打开 QQ 邮箱", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("知道了", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is b_open:
            QDesktopServices.openUrl(QUrl("https://mail.qq.com"))

    def closeEvent(self, e):
        if self._test_thread and self._test_thread.isRunning():
            self._test_thread.wait(3000)
            if self._test_thread.isRunning():
                QMessageBox.information(self, "请稍候", "正在测试邮箱连接，请等它结束再关闭。")
                e.ignore()
                return
        super().closeEvent(e)
