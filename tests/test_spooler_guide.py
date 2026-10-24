# -*- coding: utf-8 -*-
"""TC-11 打印服务启用指引测试：系统识别 / 四套系统指引完整性 / 对话框"""
import sys
from types import SimpleNamespace

import pytest

from app.core import spooler_guide as SG


class TestDetectWin:
    """TC-11.1 系统版本识别（按 build 与主次版本号）"""

    @pytest.mark.parametrize("major,minor,build,expect", [
        (6, 1, 7601, "win7"),
        (6, 1, 7600, "win7"),
        (6, 2, 9200, "win8"),
        (6, 3, 9600, "win8"),
        (10, 0, 10240, "win10"),
        (10, 0, 19045, "win10"),
        (10, 0, 22000, "win11"),
        (10, 0, 26100, "win11"),
        (10, 0, 26200, "win11"),
    ])
    def test_识别矩阵(self, monkeypatch, major, minor, build, expect):
        monkeypatch.setattr(sys, "getwindowsversion",
                            lambda: SimpleNamespace(major=major, minor=minor, build=build))
        assert SG.detect_win() == expect

    def test_本机识别合法(self):
        assert SG.detect_win() in SG.GUIDES


class TestGuides:
    """TC-11.2 四套系统指引数据完整性（方法一图形界面 + 方法二命令行）"""

    @pytest.mark.parametrize("key", ["win7", "win8", "win10", "win11"])
    def test_每套指引要素齐全(self, key):
        g = SG.guide_for(key)
        assert g["name"].startswith("Windows")
        # 方法一：至少 4 步图形界面操作，且都提到关键动作
        steps = g["gui_steps"]
        assert len(steps) >= 4
        joined = "\n".join(steps)
        assert "Print Spooler" in joined
        assert "自动" in joined and "启动" in joined
        assert "刷新" in joined
        # 方法二：管理员窗口开法（≥2 步）+ 三条命令
        assert len(g["admin_open"]) >= 2
        assert any("管理员" in s for s in g["admin_open"])
        assert "sc config Spooler start= auto" in g["cmd"]     # 注意 start= 后有空格
        assert "sc start Spooler" in g["cmd"]
        assert "sc query Spooler" in g["cmd"]
        assert "Set-Service Spooler -StartupType Automatic" in g["powershell"]
        assert "Start-Service Spooler" in g["powershell"]
        assert g["cmd_notes"]

    @pytest.mark.parametrize("key,must", [
        ("win7", "控制面板"),
        ("win8", "计算机管理"),
        ("win10", "PowerShell(管理员)"),
        ("win11", "终端(管理员)"),
    ])
    def test_各系统特有路径(self, key, must):
        g = SG.guide_for(key)
        blob = "\n".join(g["gui_steps"]) + "\n".join(g["admin_open"])
        assert must in blob

    def test_所有系统都保留通用入口(self):
        for key in SG.GUIDES:
            assert "services.msc" in "\n".join(SG.GUIDES[key]["gui_steps"])

    def test_cmd语法_等号后空格(self):
        # sc 命令 start= 后必须带空格，这是最常见的翻车点
        assert "start= auto" in SG.CMD_LINES
        assert "start=auto" not in SG.CMD_LINES

    def test_未知系统回退(self):
        g = SG.guide_for("windows99")
        assert g["key"] == "windows99"
        assert "gui_steps" in g          # 回退到 win10 内容


@pytest.mark.gui
class TestGuideDialog:
    """TC-11.3 指引对话框（离屏）：双方法页 / 步骤图渲染 / 复制功能"""

    def test_对话框构建与渲染(self, qapp):
        from app.ui.spooler_guide_dialog import SpoolerGuideDialog, StepDiagram
        dlg = SpoolerGuideDialog()
        assert dlg.windowTitle().startswith("启用打印服务")
        # 两个方法页
        from PySide6.QtWidgets import QTabWidget
        tabs = dlg.findChildren(QTabWidget)[0]
        assert tabs.count() == 2
        assert "方法一" in tabs.tabText(0) and "图" in tabs.tabText(0)
        assert "方法二" in tabs.tabText(1)
        # 步骤示意图可渲染出非空位图
        dia = dlg.findChildren(StepDiagram)
        assert dia
        pm = dia[0].grab()
        assert not pm.isNull() and pm.width() > 100
        # 命令框内容三行
        assert len(dlg.cmd_box.toPlainText().splitlines()) == 3

    def test_复制功能写入剪贴板(self, qapp):
        from PySide6.QtWidgets import QApplication, QPushButton
        from app.ui.spooler_guide_dialog import SpoolerGuideDialog
        dlg = SpoolerGuideDialog()
        copy_btn = [b for b in dlg.findChildren(QPushButton) if "复制 CMD" in b.text()][0]
        copy_btn.click()
        assert QApplication.clipboard().text() == dlg.guide["cmd"]
