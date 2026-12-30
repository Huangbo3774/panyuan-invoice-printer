# -*- coding: utf-8 -*-
"""TC-30 v2.0.0 UI 重做：表头/三行信息卡/去销售方/无重复三角/勾选与图标资源/主题"""
import os

import pytest

from app import config
from app.ui import theme


def _asset(name):
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "assets", "icons", name)


@pytest.mark.gui
class TestV2Ui:
    """TC-30 UI 质感与布局回归"""

    def test_添加按钮无重复三角(self, qapp, cfg):
        from PySide6.QtWidgets import QToolButton
        from app.ui.main_window import MainWindow
        w = MainWindow()
        add = [b for b in w.findChildren(QToolButton)
               if b.defaultAction() and b.defaultAction().text() == "添加"]
        assert add, [b.defaultAction().text() for b in w.findChildren(QToolButton)
                     if b.defaultAction()]
        assert "▾" not in add[0].defaultAction().text()
        assert add[0].menu() is not None
        w.close()

    def test_信息卡三行且没有销售方(self, qapp, cfg):
        from PySide6.QtWidgets import QFrame
        from app.ui.main_window import MainWindow
        w = MainWindow()
        assert not hasattr(w, "edit_seller")          # 销售方不再占编辑位
        meta = w.findChild(QFrame, "metaBar")
        assert meta is not None
        assert meta._lay.count() == 3                 # 三行不拥挤
        w.close()

    def test_表头完整且列宽够(self, qapp, cfg):
        from app.ui.main_window import MainWindow
        w = MainWindow()
        headers = [w.tree.headerItem().text(i) for i in range(5)]
        assert headers == ["文件名", "发票类型", "发票金额", "发生日期", "打印"]
        hdr = w.tree.header()
        assert hdr.sectionSize(1) >= 72 and hdr.sectionSize(2) >= 78
        assert hdr.sectionSize(3) >= 78 and hdr.sectionSize(4) >= 40
        w.close()

    def test_日期框宽度与无按钮(self, qapp, cfg):
        from PySide6.QtWidgets import QAbstractSpinBox
        from app.ui.main_window import MainWindow
        w = MainWindow()
        assert w.dt_date.minimumWidth() >= 150
        assert w.dt_date.buttonSymbols() == QAbstractSpinBox.ButtonSymbols.NoButtons
        w.close()

    def test_图标资源齐全且为线性描边(self):
        need = ["folder-plus", "mail", "refresh-cw", "wand-sparkles",
                "file-spreadsheet", "badge-check", "printer", "play",
                "folder-open", "settings", "info", "trash-2", "file-plus-2",
                "clipboard-plus", "search", "chevron-down", "chevron-up",
                "chevron-left", "chevron-right", "check-white"]
        for n in need:
            p = _asset(f"{n}.svg")
            assert os.path.isfile(p), n
            svg = open(p, "r", encoding="utf-8").read()
            assert "stroke" in svg, n
            assert "viewBox=\"0 0 24 24\"" in svg, n

    def test_勾选与下拉样式走淡色_不再整块蓝(self):
        qss = theme.QSS
        assert "QTreeView::indicator:checked" in qss       # 树里的打印勾选
        assert "QCheckBox::indicator:checked" in qss
        assert "rgba(91,124,245,0.22)" in qss              # 淡色选中，不是整块实心蓝
        assert "check-white.svg" in qss
        assert "chevron-down-muted.svg" in qss             # 下拉箭头 SVG，不再是黑方块
        assert "show-decoration-selected: 0" in qss

    def test_主题调色板(self, qapp):
        old_sheet = qapp.styleSheet()
        old_pal = qapp.palette()
        try:
            theme.apply_theme(qapp)
            assert qapp.palette().highlight().color().name() == "#2a3a63"
            assert qapp.styleSheet() == theme.QSS
        finally:
            qapp.setStyleSheet(old_sheet)
            qapp.setPalette(old_pal)

    def test_设置对话框按钮中文(self, qapp, cfg):
        from PySide6.QtWidgets import QDialogButtonBox
        from app.ui.settings_dialog import SettingsDialog
        s = SettingsDialog(cfg)
        bb = s.findChild(QDialogButtonBox)
        assert bb.button(QDialogButtonBox.Ok).text() == "保存"
        assert bb.button(QDialogButtonBox.Cancel).text() == "取消"
        s.close()

    def test_版本号已到2(self):
        assert config.APP_VERSION.startswith("2.0.")

    def test_发票齐全检查弹窗不报未定义(self, qapp, cfg, monkeypatch):
        """回归：v2.0.0 初版漏导入 QTextEdit，点「发票齐全检查」报 NameError"""
        from types import SimpleNamespace
        from PySide6.QtWidgets import QDialog
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.items = [object()]
        monkeypatch.setattr(w, "_run_audit", lambda: [
            SimpleNamespace(kind="交通", trip_label="差旅01", message="缺返程")])
        monkeypatch.setattr(QDialog, "exec", lambda self: 0)
        w.act_audit()
        w.close()
