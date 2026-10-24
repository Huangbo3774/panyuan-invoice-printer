# -*- coding: utf-8 -*-
"""TC-12 一键启用打印服务：ensure_spooler 全路径（mock，不改系统状态）"""
from unittest import mock

import pytest

from app.core import printers as PP


@pytest.fixture
def no_sc(monkeypatch):
    """屏蔽真实 sc 命令，测试绝不改动系统服务"""
    m = mock.MagicMock()
    monkeypatch.setattr(PP, "_sc", m)
    return m


def _seq_status(monkeypatch, seq):
    it = iter(seq)
    monkeypatch.setattr(PP, "spooler_status", lambda: next(it, seq[-1]))


class TestEnsureSpooler:
    """TC-12.1 ensure_spooler 路径与文案"""

    def test_已在运行_直接成功无需弹窗(self, monkeypatch, no_sc):
        _seq_status(monkeypatch, ["running"])
        ok, m = PP.ensure_spooler()
        assert ok and "已在运行" in m

    def test_仅停止_直接启动成功(self, monkeypatch, no_sc):
        _seq_status(monkeypatch, ["stopped", "running"])
        ok, m = PP.ensure_spooler()
        assert ok and "已启动" in m
        no_sc.assert_called()

    def test_禁用_UAC授权后运行(self, monkeypatch, no_sc):
        import ctypes
        _seq_status(monkeypatch, ["disabled", "disabled", "disabled", "running"])
        with mock.patch.object(ctypes.windll.shell32, "ShellExecuteW",
                               return_value=42) as se:
            ok, m = PP.ensure_spooler()
        assert ok and "已启用" in m
        se.assert_called_once()
        # 提权命令内容正确：设为自动 + 立即启动
        args = se.call_args[0]
        assert "sc config Spooler start= auto" in args[3]
        assert "sc start Spooler" in args[3]

    def test_UAC被取消_明确指引文案(self, monkeypatch, no_sc):
        import ctypes
        _seq_status(monkeypatch, ["disabled", "disabled"])
        with mock.patch.object(ctypes.windll.shell32, "ShellExecuteW",
                               return_value=5):     # <=32 表示未完成授权
            ok, m = PP.ensure_spooler()
        assert not ok
        assert "授权" in m and "图文" in m

    def test_轮询超时_给出原因(self, monkeypatch, no_sc):
        import ctypes
        import time
        monkeypatch.setattr(time, "sleep", lambda s: None)
        _seq_status(monkeypatch, ["disabled", "disabled"])
        with mock.patch.object(ctypes.windll.shell32, "ShellExecuteW",
                               return_value=42):
            ok, m = PP.ensure_spooler()
        assert not ok and "超时" in m


@pytest.mark.gui
class TestSpoolerWorker:
    """TC-12.2 后台线程信号（不触碰真实提权）"""

    def test_worker_信号与结果(self, qapp, monkeypatch):
        from app.core.pipeline import SpoolerWorker
        monkeypatch.setattr(PP, "spooler_status", lambda: "running")
        w = SpoolerWorker()
        got = {}
        w.done.connect(lambda ok, m: got.update(ok=ok, m=m))
        w.run()          # 同步执行（不 start，避免线程开销）
        assert got["ok"] is True

    def test_打印失败弹窗路径存在(self, qapp):
        from app.ui.main_window import MainWindow
        assert hasattr(MainWindow, "_run_spooler_enable")
