# -*- coding: utf-8 -*-
"""打印机中心：枚举/默认/测试页 + 连接局域网共享打印机 + 打印服务自检"""
from __future__ import annotations

import os
import tempfile

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QTableWidget, QTableWidgetItem,
                               QTabWidget, QVBoxLayout, QWidget)

from ..config import Config
from ..core import printers
from ..core.printing import make_test_pdf, print_pdfs


class LanScanWorker(QThread):
    found = Signal(list)
    done = Signal()

    def run(self):
        try:
            self.found.emit(printers.discover_network_printers())
        finally:
            self.done.emit()


class PrinterDialog(QDialog):
    def __init__(self, cfg: Config, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("打印机中心")
        self.resize(760, 560)
        self.lan_worker: LanScanWorker | None = None
        self._build_ui()
        self.refresh()

    # ---------------------------------------------------------------- UI
    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        self.service_label = QLabel()
        self.service_label.setProperty("class", "warn")
        self.service_label.setWordWrap(True)
        self.btn_service = QPushButton("一键自动启用")
        self.btn_service.setProperty("class", "primary")
        self.btn_service.clicked.connect(self._enable_spooler)
        self.btn_guide = QPushButton("图文启用指引（按你的系统）")
        self.btn_guide.clicked.connect(self._open_guide)
        row = QHBoxLayout()
        row.addWidget(self.service_label, 1)
        row.addWidget(self.btn_guide)
        row.addWidget(self.btn_service)
        lay.addLayout(row)

        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        # --- Tab1 已安装打印机 ---
        tab1 = QWidget()
        v1 = QVBoxLayout(tab1)
        v1.setContentsMargins(0, 8, 0, 0)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["打印机", "端口", "状态", "来源", "默认"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.doubleClicked.connect(self._set_default_by_row)
        v1.addWidget(self.table)
        bar1 = QHBoxLayout()
        b_refresh = QPushButton("刷新")
        b_refresh.clicked.connect(self.refresh)
        b_default = QPushButton("设为默认")
        b_default.clicked.connect(self._set_default)
        b_test = QPushButton("打印测试页")
        b_test.clicked.connect(self._test_page)
        for b in (b_refresh, b_default, b_test):
            bar1.addWidget(b)
        bar1.addStretch(1)
        v1.addLayout(bar1)
        tabs.addTab(tab1, "已安装打印机")

        # --- Tab2 局域网共享 ---
        tab2 = QWidget()
        v2 = QVBoxLayout(tab2)
        v2.setContentsMargins(0, 8, 0, 0)
        tip = QLabel("扫描工作组的共享打印机，双击列表一键连接；连不上时也可手动输入 \\计算机名\\打印机名")
        tip.setProperty("class", "dim")
        tip.setWordWrap(True)
        v2.addWidget(tip)
        self.lan_table = QTableWidget(0, 1)
        self.lan_table.setHorizontalHeaderLabels(["局域网共享打印机（双击连接）"])
        self.lan_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.lan_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.lan_table.doubleClicked.connect(self._connect_lan)
        v2.addWidget(self.lan_table, 1)
        bar2 = QHBoxLayout()
        self.btn_scan = QPushButton("扫描局域网")
        self.btn_scan.setProperty("class", "primary")
        self.btn_scan.clicked.connect(self._scan_lan)
        bar2.addWidget(self.btn_scan)
        bar2.addSpacing(12)
        self.edit_unc = QLineEdit()
        self.edit_unc.setPlaceholderText(r"\\计算机名\打印机名")
        self.edit_unc.setMinimumWidth(240)
        self.btn_connect = QPushButton("连接")
        self.btn_connect.clicked.connect(self._connect_manual)
        bar2.addWidget(QLabel("手动连接："))
        bar2.addWidget(self.edit_unc, 1)
        bar2.addWidget(self.btn_connect)
        v2.addLayout(bar2)
        tabs.addTab(tab2, "局域网共享")

        self.log = QLabel("就绪")
        self.log.setProperty("class", "dim")
        self.log.setWordWrap(True)
        lay.addWidget(self.log)

    # ---------------------------------------------------------------- 动作
    def refresh(self):
        st = printers.spooler_status()
        if st == "running":
            self.service_label.setText("")
            self.btn_service.hide()
        elif st == "disabled":
            self.service_label.setText("⚠ 打印后台服务（Spooler）已被禁用，所有打印机功能不可用——这常是「连不上打印机」的原因")
            self.btn_service.show()
        else:
            self.service_label.setText("⚠ 打印后台服务（Spooler）未运行，打印机功能不可用")
            self.btn_service.show()
        if st != "running":
            self.table.setRowCount(0)
            return
        try:
            plist = printers.list_printers()
        except Exception as e:
            self.log.setText(f"枚举打印机失败：{e}")
            return
        self.table.setRowCount(len(plist))
        for i, p in enumerate(plist):
            self.table.setItem(i, 0, QTableWidgetItem(p["name"]))
            self.table.setItem(i, 1, QTableWidgetItem(p["port"]))
            self.table.setItem(i, 2, QTableWidgetItem(p["status"]))
            self.table.setItem(i, 3, QTableWidgetItem("网络共享" if p["network"] else "本机"))
            it = QTableWidgetItem("●" if p["default"] else "")
            it.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(i, 4, it)
        self.log.setText(f"共 {len(plist)} 台打印机")

    def _enable_spooler(self):
        """真正的一键启用：后台执行、全程提示、结束自动检测刷新"""
        if getattr(self, "_spooler_worker", None) and self._spooler_worker.isRunning():
            return
        self.btn_service.setEnabled(False)
        self.btn_guide.setEnabled(False)
        self.btn_service.setText("正在启用……")
        from ..core.pipeline import SpoolerWorker
        self._spooler_worker = SpoolerWorker(self)

        def on_msg(m):
            self.log.setText(m)

        def on_done(ok, m):
            self.btn_service.setEnabled(True)
            self.btn_guide.setEnabled(True)
            self.btn_service.setText("一键自动启用")
            self.refresh()
            if ok:
                QMessageBox.information(self, "启用成功", m + "\n\n现在可以正常使用打印机功能了。")
            else:
                box = QMessageBox(self)
                box.setWindowTitle("未能启用")
                box.setText(m)
                b_guide = box.addButton("查看图文启用指引", QMessageBox.ButtonRole.AcceptRole)
                box.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
                box.exec()
                if box.clickedButton() is b_guide:
                    self._open_guide()

        self._spooler_worker.msg.connect(on_msg)
        self._spooler_worker.done.connect(on_done)
        self._spooler_worker.start()

    def _open_guide(self):
        from .spooler_guide_dialog import SpoolerGuideDialog
        SpoolerGuideDialog(self, on_refresh=self.refresh).exec()

    def _selected_printer(self) -> str | None:
        sel = self.table.selectionModel().selectedRows()
        if not sel:
            QMessageBox.information(self, "提示", "请先在列表中选择一台打印机")
            return None
        return self.table.item(sel[0].row(), 0).text()

    def _set_default_by_row(self, index):
        name = self.table.item(index.row(), 0).text()
        try:
            printers.set_default(name)
            self.log.setText(f"已设为默认：{name}")
            self.refresh()
        except Exception as e:
            QMessageBox.warning(self, "失败", f"设置默认打印机失败：{e}")

    def _set_default(self):
        name = self._selected_printer()
        if name:
            self._set_default_by_name(name)

    def _set_default_by_name(self, name):
        try:
            printers.set_default(name)
            self.log.setText(f"已设为默认：{name}")
            self.refresh()
        except Exception as e:
            QMessageBox.warning(self, "失败", f"设置默认打印机失败：{e}")

    def _test_page(self):
        name = self._selected_printer()
        if not name:
            return
        pdf = make_test_pdf(os.path.join(tempfile.gettempdir(), "bx_test.pdf"))
        results, notes = print_pdfs([(pdf, "磐远发票批量打印助手-测试页")], name)
        err = results[0][1] if results else "未知错误"
        msg = "测试页已发送到打印机，请查收。" if not err else f"打印失败：{err}"
        if notes:
            msg += "\n" + "\n".join(notes)
        (QMessageBox.information if not err else QMessageBox.warning)(self, "打印测试页", msg)

    def _scan_lan(self):
        self.btn_scan.setEnabled(False)
        self.lan_table.setRowCount(0)
        self.log.setText("正在扫描局域网（约 10-30 秒）……")
        self.lan_worker = LanScanWorker(self)
        self.lan_worker.found.connect(self._lan_done)
        self.lan_worker.finished.connect(self.lan_worker.deleteLater)
        self.lan_worker.start()

    def _lan_done(self, shares: list):
        self.btn_scan.setEnabled(True)
        self.lan_table.setRowCount(len(shares))
        for i, unc in enumerate(shares):
            self.lan_table.setItem(i, 0, QTableWidgetItem(unc))
        self.log.setText(f"发现 {len(shares)} 台共享打印机" if shares
                         else "未发现共享打印机（需同一工作组/网段，或手动输入路径连接）")

    def _connect_lan(self, index):
        self._connect(self.lan_table.item(index.row(), 0).text())

    def _connect_manual(self):
        unc = self.edit_unc.text().strip()
        if unc:
            self._connect(unc)

    def _connect(self, unc: str):
        self.log.setText(f"正在连接 {unc} ……")
        err = printers.connect_share(unc)
        if err:
            QMessageBox.warning(self, "连接失败",
                                f"{err}\n\n排查建议：\n"
                                "1. 确认对方电脑已共享该打印机且开着机\n"
                                "2. 确认本机与对方在同一局域网/VPN\n"
                                "3. 尝试在文件资源管理器打开 \\\\计算机名 查看是否可见")
        else:
            self.log.setText(f"连接成功：{unc}")
            QMessageBox.information(self, "成功", f"已连接 {unc}")
            self.refresh()
