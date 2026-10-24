# -*- coding: utf-8 -*-
"""TC-14 打印机自动直选：唯一真实打印机不弹选择框 / 记住上次选择"""
import os
from datetime import date

import pytest
from PySide6.QtCore import QObject, Signal

from app.core import printers as PP


def _p(name, port="USB001", default=False):
    return {"name": name, "port": port, "default": default, "status": "就绪",
            "location": "", "jobs": 0, "shared": False, "network": port.startswith("\\\\")}


PDF = _p("Microsoft Print to PDF", "PORTPROMPT:")
XPS = _p("Microsoft XPS Document Writer", "XPSPORT:")
FAX = _p("Fax", "SHRFAX:")
HP = _p("HP LaserJet Pro M404", "USB001")
RICOH = _p("Ricoh 共享打印机", r"\\PRINTSRV\Ricoh")


class TestVirtualDetect:
    """TC-14.1 虚拟打印机识别"""

    @pytest.mark.parametrize("p,virtual", [
        (PDF, True), (XPS, True), (FAX, True),
        (_p("发送到 OneNote 16", "nul:"), True),
        (_p("OneNote (Desktop)", "PORTPROMPT:"), True),
        (_p("Adobe PDF", "PORTPROMPT:"), True),
        (HP, False), (RICOH, False),
        (_p("Canon iP1100", "9100端口"), False),
    ])
    def test_识别(self, p, virtual):
        assert PP.is_virtual_printer(p) is virtual

    def test_过滤真实打印机(self):
        real = PP.real_printers([PDF, XPS, FAX, HP])
        assert [p["name"] for p in real] == [HP["name"]]


class TestPickPrinter:
    """TC-14.2 自动选规则"""

    def test_唯一真实打印机_自动选它(self):
        assert PP.pick_printer([PDF, XPS, HP], remembered="") == HP["name"]

    def test_上次选择仍在_优先沿用(self):
        assert PP.pick_printer([PDF, HP, RICOH], remembered=HP["name"]) == HP["name"]

    def test_上次选了虚拟打印机_也尊重(self):
        assert PP.pick_printer([PDF, HP], remembered=PDF["name"]) == PDF["name"]

    def test_上次选择已卸载_回退唯一真实(self):
        assert PP.pick_printer([PDF, HP], remembered="旧打印机") == HP["name"]

    def test_多台真实且无记忆_需手选(self):
        assert PP.pick_printer([PDF, HP, RICOH], remembered="") is None

    def test_只有虚拟打印机_需手选(self):
        assert PP.pick_printer([PDF, XPS], remembered="") is None


@pytest.mark.gui
class TestAutoPrintFlow:
    """TC-14.3 一键打印自动直连（不弹选择框）"""

    @pytest.fixture
    def window_with_item(self, qapp, tmp_path):
        from app.models import InvoiceItem, uid_for
        from app.ui.main_window import MainWindow
        import fitz
        pdf = str(tmp_path / "one.pdf")
        doc = fitz.open()
        doc.new_page(width=595, height=842)
        doc.save(pdf)
        doc.close()
        w = MainWindow()
        w.output_dir = str(tmp_path)
        it = InvoiceItem(uid=uid_for(pdf), source_path=pdf, kind="pdf")
        it.pdf_path = pdf
        it.pages = 1
        it.include_print = True
        it.date = date(2026, 6, 8)
        it.amount = 10.0
        w.items = [it]
        w.rebuild_tree()
        yield w
        w.close()

    def _fake_worker(self, monkeypatch):
        from app.ui import main_window as mw
        calls = []

        class FakeWorker(QObject):
            progress = Signal(int, int, str)
            done = Signal(list, list)

            def __init__(self, files, printer, dpi_cap, parent=None):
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

    def test_唯一真实打印机_直连不弹框(self, window_with_item, monkeypatch):
        calls = self._fake_worker(monkeypatch)
        monkeypatch.setattr(PP, "list_printers", lambda: [PDF, XPS, HP])
        # 任何 QDialog.exec 弹出即失败（自动路径不应出现选择框）
        monkeypatch.setattr("PySide6.QtWidgets.QDialog.exec",
                            lambda self=None: pytest.fail("不应弹出选择框"))
        window_with_item.act_print(manual=False)
        assert calls and calls[0]["printer"] == HP["name"]
        assert len(calls[0]["files"]) == 1
        assert window_with_item.cfg.get("printer_name") == HP["name"]

    def test_手动模式仍弹选择框(self, window_with_item, monkeypatch):
        self._fake_worker(monkeypatch)
        monkeypatch.setattr(PP, "list_printers", lambda: [PDF, HP, RICOH])
        shown = {"n": 0}

        def fake_exec(self=None):
            shown["n"] += 1
            return 0   # Rejected → 取消

        monkeypatch.setattr("PySide6.QtWidgets.QDialog.exec", fake_exec)
        window_with_item.act_print(manual=True)
        assert shown["n"] == 1   # 多台真实且无记忆 → 弹选择框
