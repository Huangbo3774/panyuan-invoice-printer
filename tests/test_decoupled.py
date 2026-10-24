# -*- coding: utf-8 -*-
"""TC-17 功能解耦：直接打印（不建清单）与 扫描不自动命名"""
import os
from datetime import date
from unittest import mock

import pytest
from PySide6.QtCore import QObject, Signal

from app.models import InvoiceItem, uid_for


@pytest.mark.gui
class TestDirectPrint:
    """TC-17.1 直接打印文件/文件夹（独立工作流）"""

    @pytest.fixture
    def window(self, qapp, tmp_path):
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path)
        yield w
        w.close()

    def _fake(self, monkeypatch):
        from app.ui import main_window as mw
        calls = []

        class FakeWorker(QObject):
            progress = Signal(int, int, str)
            done = Signal(list, list)

            def __init__(self, files, printer, dpi, parent=None):
                super().__init__()
                calls.append({"files": list(files), "printer": printer})

            def start(self):
                pass

            def cancel(self):
                pass

            def isRunning(self):
                return False
        monkeypatch.setattr(mw, "PrintWorker", FakeWorker)
        return calls

    def test_直接打印文件(self, window, monkeypatch, tmp_path):
        from app.ui import main_window as mw
        calls = self._fake(monkeypatch)
        monkeypatch.setattr(mw.MainWindow, "_choose_printer", lambda self, manual=False: "HP直印")
        f1 = str(tmp_path / "a.pdf")
        f2 = str(tmp_path / "b.pdf")
        for f in (f1, f2):
            open(f, "wb").write(b"%PDF-1.4")
        import app.ui.main_window as m
        monkeypatch.setattr(m.QFileDialog, "getOpenFileNames",
                            staticmethod(lambda *a, **k: ([f1, f2], "PDF")))
        window.act_print_files_direct()
        assert len(calls) == 1 and calls[0]["printer"] == "HP直印"
        assert [os.path.basename(p) for p, _n in calls[0]["files"]] == ["a.pdf", "b.pdf"]

    def test_直接打印文件夹_自然排序含子目录(self, window, monkeypatch, tmp_path):
        from app.ui import main_window as mw
        calls = self._fake(monkeypatch)
        monkeypatch.setattr(mw.MainWindow, "_choose_printer", lambda self, manual=False: "HP直印")
        monkeypatch.setattr(mw.QFileDialog, "getExistingDirectory",
                            staticmethod(lambda *a, **k: str(tmp_path)))
        (tmp_path / "1.pdf").write_bytes(b"%PDF")
        (tmp_path / "10.pdf").write_bytes(b"%PDF")
        (tmp_path / "2.pdf").write_bytes(b"%PDF")
        sub = tmp_path / "子目录"
        sub.mkdir()
        (sub / "3.pdf").write_bytes(b"%PDF")
        window.act_print_folder_direct()
        got = [os.path.basename(p) for p, _n in calls[0]["files"]]
        # 顺序约定：本层文件自然序（1,2,10 而非 1,10,2），子文件夹随后
        assert got == ["1.pdf", "2.pdf", "10.pdf", "3.pdf"], got

    def test_自然排序键(self):
        from app.ui.main_window import MainWindow
        k = MainWindow._natural_key
        assert k("a2") < k("a10")
        assert k("发票10张.pdf") > k("发票9张.pdf")


class TestScanNoAutoRename:
    """TC-17.2 扫描后自动命名可关（只识别预览，不动输出文件）"""

    def test_关闭时不调用命名(self, qapp, tmp_path, monkeypatch, cfg):
        from app.ui import main_window as mw
        w = mw.MainWindow()
        w.output_dir = str(tmp_path)
        w.cfg.set("scan_auto_rename", False)
        called = []
        monkeypatch.setattr(mw.MainWindow, "act_rename_silent",
                            lambda self: called.append(1))
        it = InvoiceItem(uid=uid_for("s"), source_path="C:/s.pdf", kind="pdf")
        it.date = date(2026, 6, 8)
        w._scan_done([it], [], {"new": 1, "updated": 0, "kept": 0})
        assert called == []                      # 未自动命名
        assert "一键命名" in w.status_text.text()  # 有指引
        # 打开时默认仍自动命名
        w.cfg.set("scan_auto_rename", True)
        w._scan_done([it], [], {"new": 1, "updated": 0, "kept": 0})
        assert called == [1]
        w.close()
