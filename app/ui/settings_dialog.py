# -*- coding: utf-8 -*-
"""设置：输出目录 / 差旅间隔 / 命名模板 / OCR / 打印精度 / 科目映射"""
from __future__ import annotations

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..config import ALL_CATEGORIES, Config
from ..core.renamer import build_name
from ..models import InvoiceItem


class SettingsDialog(QDialog):
    def __init__(self, cfg: Config, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("设置")
        self.resize(560, 520)
        self._build_ui()

    def _build_ui(self):
        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.edit_out = QLineEdit(self.cfg.get("output_dir", ""))
        btn_out = QPushButton("浏览…")
        btn_out.clicked.connect(self._pick_out)
        h = QHBoxLayout()
        h.addWidget(self.edit_out, 1)
        h.addWidget(btn_out)
        form.addRow("默认输出目录（空=扫描目录旁 自动建「报销整理输出」）", h)

        self.spin_gap = QSpinBox()
        self.spin_gap.setRange(1, 30)
        self.spin_gap.setValue(self.cfg.get("trip_gap_days", 3))
        form.addRow("差旅切分间隔（天）", self.spin_gap)

        self.edit_tpl = QLineEdit(self.cfg.get("name_template", ""))
        self.edit_tpl.textChanged.connect(self._preview_tpl)
        form.addRow("命名模板", self.edit_tpl)
        self.tpl_preview = QLabel()
        self.tpl_preview.setProperty("class", "dim")
        form.addRow("", self.tpl_preview)

        self.chk_ocr = QCheckBox("启用本地 OCR（识别拍照/截图发票，首次使用加载稍慢）")
        self.chk_ocr.setChecked(self.cfg.get("use_ocr", True))
        form.addRow("", self.chk_ocr)

        self.chk_auto_rename = QCheckBox("扫描后自动命名归档（关掉=只识别预览，稍后手动点「一键命名」）")
        self.chk_auto_rename.setChecked(self.cfg.get("scan_auto_rename", True))
        form.addRow("", self.chk_auto_rename)

        self.chk_auto_update = QCheckBox("启动时自动检查更新（只查新版本号，不上传任何数据）")
        self.chk_auto_update.setChecked(self.cfg.get("auto_update", True))
        form.addRow("", self.chk_auto_update)

        self.btn_mail = QPushButton("邮箱收取设置（QQ 邮箱授权码 / 存放位置 / 启动自动收）…")
        self.btn_mail.clicked.connect(self._open_mail)
        form.addRow("", self.btn_mail)

        self.combo_dpi = QComboBox()
        for v in (300, 400, 600, 1200):
            self.combo_dpi.addItem(f"{v} DPI", v)
        self.combo_dpi.setCurrentIndex(2)
        for i in range(self.combo_dpi.count()):
            if self.combo_dpi.itemData(i) == self.cfg.get("print_dpi_cap", 600):
                self.combo_dpi.setCurrentIndex(i)
        form.addRow("打印渲染精度上限", self.combo_dpi)

        lay.addLayout(form)

        lay.addWidget(QLabel("台账「科目类型」映射："))
        self.table = QTableWidget(len(ALL_CATEGORIES), 2)
        self.table.setHorizontalHeaderLabels(["票据分类", "台账科目类型"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        smap = self.cfg.get("subject_map", {})
        for i, cat in enumerate(ALL_CATEGORIES):
            it = QTableWidgetItem(cat)
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(i, 0, it)
            self.table.setItem(i, 1, QTableWidgetItem(smap.get(cat, cat)))
        lay.addWidget(self.table, 1)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("保存")
        bb.button(QDialogButtonBox.Cancel).setText("取消")
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._preview_tpl()

    def _pick_out(self):
        from PySide6.QtWidgets import QFileDialog
        d = QFileDialog.getExistingDirectory(self, "选择输出目录", self.edit_out.text() or "")
        if d:
            self.edit_out.setText(d)

    def _open_mail(self):
        from .mail_dialog import MailDialog
        MailDialog(self.cfg, self).exec()

    def _preview_tpl(self):
        it = InvoiceItem(uid="x", source_path="C:/示例/发票.pdf")
        from datetime import date
        it.date = date(2026, 7, 14)
        it.amount = 1099
        it.category = "飞机"
        it.content = "电子行程单"
        self.tpl_preview.setText("示例：" + build_name(it, self.edit_tpl.text() or "{date}-{amount}元-{category}-{content}"))

    def _save(self):
        self.cfg.set("output_dir", self.edit_out.text().strip())
        self.cfg.set("trip_gap_days", self.spin_gap.value())
        self.cfg.set("name_template", self.edit_tpl.text().strip() or "{date}-{amount}元-{category}-{content}")
        self.cfg.set("use_ocr", self.chk_ocr.isChecked())
        self.cfg.set("scan_auto_rename", self.chk_auto_rename.isChecked())
        self.cfg.set("auto_update", self.chk_auto_update.isChecked())
        self.cfg.set("print_dpi_cap", self.combo_dpi.currentData())
        smap = dict(self.cfg.get("subject_map", {}))
        for i in range(self.table.rowCount()):
            cat = self.table.item(i, 0).text()
            v = self.table.item(i, 1).text().strip()
            if v:
                smap[cat] = v
        self.cfg.set("subject_map", smap)
        self.cfg.save()
        self.accept()
