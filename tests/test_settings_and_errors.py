# -*- coding: utf-8 -*-
"""TC-15 设置对话框与错误可见性
背景：设置按钮“点了没反应”——QPushButton 忘了导入，构造异常被 Qt 静默吞掉。
本组测试保证：对话框可打开可保存；任何工具栏动作出错必弹框+写日志。"""
import os
from unittest import mock

import pytest


@pytest.mark.gui
class TestSettingsDialog:
    """TC-15.1 设置对话框（回归：v1.3.4 及之前点开即崩）"""

    def test_构造与显示(self, qapp, cfg):
        from app.ui.settings_dialog import SettingsDialog
        dlg = SettingsDialog(cfg)
        dlg.show()
        qapp.processEvents()
        assert dlg.windowTitle() == "设置"
        assert dlg.spin_gap.value() == cfg.get("trip_gap_days")
        assert "示例" in dlg.tpl_preview.text()
        dlg.close()

    def test_修改并保存(self, qapp, cfg, monkeypatch):
        from app.ui.settings_dialog import SettingsDialog
        dlg = SettingsDialog(cfg)
        dlg.spin_gap.setValue(7)
        dlg.edit_tpl.setText("{date}-{category}-{amount}元")
        dlg.chk_ocr.setChecked(False)
        # 直接调用保存逻辑（跳过按钮）
        dlg._save()
        assert cfg.get("trip_gap_days") == 7
        assert cfg.get("name_template") == "{date}-{category}-{amount}元"
        assert cfg.get("use_ocr") is False
        # 磁盘往返
        from app.config import Config
        assert Config().get("trip_gap_days") == 7

    def test_输出目录浏览按钮存在(self, qapp, cfg):
        from PySide6.QtWidgets import QPushButton
        from app.ui.settings_dialog import SettingsDialog
        dlg = SettingsDialog(cfg)
        btns = [b.text() for b in dlg.findChildren(QPushButton)]
        assert any("浏览" in t for t in btns)


@pytest.mark.gui
class TestErrorVisibility:
    """TC-15.2 出错必被看见（工具栏动作保护 + 日志）"""

    def test_工具栏动作异常_弹框不静默(self, qapp, monkeypatch):
        from PySide6.QtWidgets import QMessageBox, QMainWindow
        from app.ui.main_window import MainWindow
        recorded = {}
        monkeypatch.setattr(QMessageBox, "critical",
                            staticmethod(lambda *a, **k: recorded.update(
                                title=a[1] if len(a) > 1 else "", text=a[2] if len(a) > 2 else "")))
        mw = QMainWindow()
        tb = mw.addToolBar("t")
        MainWindow._add_action(tb, "坏按钮", lambda: 1 / 0, "x")
        tb.actions()[0].trigger()          # 触发会抛 ZeroDivisionError 的槽
        assert "操作出错" in recorded.get("title", "")
        assert "ZeroDivisionError" in recorded.get("text", "")
        mw.close()

    def test_错误日志落盘(self, tmp_path, monkeypatch):
        from app.core import applog
        monkeypatch.setattr(applog, "_log_path", lambda: str(tmp_path / "errors.log"))
        p = applog.log_error("ValueError: 测试错误\n  at somewhere")
        assert os.path.isfile(p)
        assert "测试错误" in open(p, encoding="utf-8").read()

    def test_全局异常钩子安装(self, qapp, monkeypatch):
        import sys
        from app.core import applog
        old = sys.excepthook
        monkeypatch.setattr(applog, "_log_path", lambda: os.devnull)
        try:
            applog.install_excepthook()
            assert sys.excepthook is not old
        finally:
            sys.excepthook = old

    def test_打印机中心可构造(self, qapp, cfg):
        from app.ui.printer_dialog import PrinterDialog
        dlg = PrinterDialog(cfg)
        assert dlg.windowTitle() == "打印机中心"
        dlg.close()
