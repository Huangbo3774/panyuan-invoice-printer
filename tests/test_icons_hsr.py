# -*- coding: utf-8 -*-
"""TC-27 高铁分类 + 新图标体系（lucide SVG 按钮 + 彩色 emoji 类型）"""
import pytest

from app import config
from app.core import classifier


class TestHSRCategory:
    """TC-27.1 高铁/动车细分（G/D/C 车次）与台账映射"""

    @pytest.mark.parametrize("text,expect", [
        ("电子发票（铁路电子客票） 博罗站 广州东站 D7115", "高铁"),
        ("铁路电子客票 G1234 二等座", "高铁"),
        ("铁路电子客票 C2001 商务座", "高铁"),
        ("铁路电子客票 K520 硬卧", "火车"),
        ("铁路电子客票 1462 次 各班次", "火车"),
        ("铁路电子客票 二等座", "火车"),
    ])
    def test_车次细分(self, text, expect):
        cat, include = classifier.classify(text, "x.pdf")
        assert cat == expect and include

    def test_高铁在分类列表与台账映射(self):
        assert "高铁" in config.ALL_CATEGORIES
        assert config.DEFAULT_SUBJECT_MAP["高铁"] == "火车"    # 台账科目仍叫火车


class TestIconSystem:
    """TC-27.2 图标体系（offscreen 下只断言非空/结构，真实彩色由实机验证）"""

    def test_分类emoji映射齐全(self, qapp):
        from app.ui import icons
        for cat in config.ALL_CATEGORIES:
            assert cat in icons.CATEGORY_EMOJI, cat
        assert icons.CATEGORY_EMOJI["飞机"] == "✈️"
        assert icons.CATEGORY_EMOJI["火车"] == "🚂"
        assert icons.CATEGORY_EMOJI["高铁"] == "🚄"
        assert icons.CATEGORY_EMOJI["出租车"] == "🚕"
        assert icons.CATEGORY_EMOJI["住宿"] == "🏨"

    def test_图标非空且按内容细化(self, qapp):
        from app.models import InvoiceItem
        from app.ui import icons
        it = InvoiceItem(uid="a", source_path="C:/a.pdf")
        it.category, it.content = "其他", "报销单"
        report_icon = icons.icon_for_item(it)
        it.content = "发票"
        other_icon = icons.icon_for_item(it)
        assert not report_icon.isNull() and not other_icon.isNull()
        # 报销单📋 与 其他📄 是不同图标
        assert report_icon.cacheKey() != other_icon.cacheKey()
        assert not icons.icon_group().isNull()

    def test_svg动作图标加载(self, qapp):
        from app.ui import icons
        for name in ("folder-plus", "refresh-cw", "wand-sparkles",
                     "file-spreadsheet", "badge-check", "printer", "play",
                     "combine", "folder-open", "settings", "info", "trash-2"):
            ic = icons.svg_icon(name)
            assert not ic.isNull(), name
            pm = ic.pixmap(18, 18)
            assert not pm.isNull() and pm.width() == 18

    def test_工具栏按钮全部带图标且文字无emoji(self, qapp, tmp_path):
        from PySide6.QtWidgets import QToolBar, QToolButton
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path)
        bar = w.findChildren(QToolBar)[0]
        acts = [a for a in bar.actions() if a.text()]
        assert acts and all(not a.icon().isNull() for a in acts)
        for a in acts:
            assert not any(ord(ch) > 0x1F000 for ch in a.text()), a.text()  # 无 emoji
        btns = [b for b in w.findChildren(QToolButton) if b.defaultAction()
                and b.defaultAction().text()]
        assert all(not b.defaultAction().icon().isNull() for b in btns)
        w.close()


class TestOutlineAndToolbar:
    """TC-27.3 lucide 线框修复（fill 清空）与工具栏图标+文字并排"""

    def test_线框图标非实心(self, qapp):
        from app.ui import icons
        pm = icons.svg_icon("combine").pixmap(36, 36)
        img = pm.toImage()
        assert img.pixelColor(18, 18).alpha() == 0          # 中心透明（线框非实心）
        colored = sum(1 for x in range(36) for y in range(36)
                      if img.pixelColor(x, y).alpha() > 40)
        assert 80 < colored < 900                            # 有描边且不至于填满

    def test_工具栏图标文字并排(self, qapp, tmp_path):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QToolBar
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path)
        bar = w.findChildren(QToolBar)[0]
        assert bar.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        w.close()
