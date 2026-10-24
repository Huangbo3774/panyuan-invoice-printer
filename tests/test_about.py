# -*- coding: utf-8 -*-
"""TC-18 关于我们：作者联系方式完整、邮箱可复制、入口可达"""
import pytest


@pytest.mark.gui
class TestAbout:
    """TC-18.1 关于对话框"""

    def test_构造与联系方式完整(self, qapp):
        from PySide6.QtWidgets import QLabel
        from app.config import APP_NAME, APP_VERSION
        from app.ui.about_dialog import AboutDialog, ADDRESS, AUTHOR, EMAIL
        dlg = AboutDialog()
        dlg.show()
        qapp.processEvents()
        assert dlg.windowTitle() == f"关于 {APP_NAME}"
        all_text = " ".join(l.text() for l in dlg.findChildren(QLabel))
        assert AUTHOR in all_text
        assert EMAIL in all_text
        assert ADDRESS in all_text
        assert APP_VERSION in all_text
        dlg.close()

    def test_复制邮箱写剪贴板(self, qapp):
        from PySide6.QtWidgets import QApplication
        from app.ui.about_dialog import AboutDialog, EMAIL
        dlg = AboutDialog()
        dlg.b_copy.click()
        assert QApplication.clipboard().text() == EMAIL
        dlg.close()

    def test_主窗口有关于入口和图标(self, qapp, tmp_path):
        from PySide6.QtWidgets import QToolBar
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path)
        bar = w.findChildren(QToolBar)[0]
        texts = [a.text() for a in bar.actions() if a.text()]
        assert any("关于" in t for t in texts)
        assert not w.windowIcon().isNull()          # 应用图标已设置
        w.close()
