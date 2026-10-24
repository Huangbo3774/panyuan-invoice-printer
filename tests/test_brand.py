# -*- coding: utf-8 -*-
"""TC-20 品牌素材：磐远 Logo 全链路（窗口图标/关于页/打包入 assets）"""
import os

import pytest


@pytest.mark.gui
class TestBrand:
    def test_窗口图标来自素材包(self, qapp, tmp_path):
        from PySide6.QtGui import QIcon
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path)
        icon = w.windowIcon()
        assert not icon.isNull()
        pm = icon.pixmap(64, 64)
        assert not pm.isNull()
        w.close()

    def test_关于页使用素材logo(self, qapp):
        from PySide6.QtWidgets import QLabel
        from app.ui.about_dialog import AboutDialog, _asset
        assert _asset("icon_128.png")                      # 素材可定位
        dlg = AboutDialog()
        pm_labels = [l for l in dlg.findChildren(QLabel)
                     if l.pixmap() is not None and not l.pixmap().isNull()]
        assert pm_labels                                    # logo 已渲染
        dlg.close()

    def test_splash素材存在且可加载(self):
        from app.ui.about_dialog import _asset
        p = _asset("splash_1440x1080.png")
        assert p and os.path.isfile(p)

    def test_打包包含assets(self):
        exe_dir = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "dist", "磐远发票批量打印助手")
        if not os.path.isdir(exe_dir):
            pytest.skip("未打包")
        assert os.path.isfile(os.path.join(exe_dir, "assets", "icon_128.png"))
        assert os.path.isfile(os.path.join(exe_dir, "assets", "app_icon.ico"))
