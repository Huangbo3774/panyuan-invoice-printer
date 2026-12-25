# -*- coding: utf-8 -*-
"""TC-22 交通发车时间排序 + 导出合并 A4 PDF"""
import os
from datetime import date

import pytest
import fitz

from app.core import audit, exportpdf, recognizer, trip_grouper
from app.models import InvoiceItem


def _it(uid, cat, amount=100.0, d=None, content="发票", origin="", dest="",
        time_str="", date_text="", paired_uid=""):
    it = InvoiceItem(uid=uid, source_path=f"C:/{uid}.pdf", kind="pdf")
    it.category, it.amount, it.date = cat, amount, d
    it.content, it.origin, it.dest = content, origin, dest
    it.time_str, it.date_text, it.paired_uid = time_str, date_text, paired_uid
    return it


class TestParseTime:
    """TC-22.1 发车/起飞/上车时间提取"""

    def test_火车开车时间(self):
        t = "广州南 咸阳西 G1234 2026年12月08日 14:39开 05车10F号"
        assert recognizer.parse_time(t, "火车") == "14:39"

    def test_航班时刻(self):
        t = "日期 时间 2026年06月08日 09:00 EYXEAAMD"
        assert recognizer.parse_time(t, "飞机") == "09:00"

    def test_滴滴上车时间(self):
        t = "1 快车 11-24 09:11 周二 咸阳市 白马河路|宜必思酒店"
        assert recognizer.parse_time(t, "网约车") == "09:11"

    def test_无时间返回空(self):
        assert recognizer.parse_time("没有任何时刻信息", "火车") == ""


class TestSameDayOrder:
    """TC-22.2 同日多段交通按发车时间排序（咸阳→郑州→晋城 去程/返程）"""

    def test_四段火车按时间排好(self):
        items = [
            _it("t4", "火车", 249, date(2026, 12, 9), "铁路电子客票",
                "郑州东站", "咸阳西站", "17:39"),
            _it("t2", "火车", 255, date(2026, 12, 8), "铁路电子客票",
                "咸阳北站", "郑州东站", "14:39"),
            _it("t3", "火车", 67, date(2026, 12, 9), "铁路电子客票",
                "晋城东站", "郑州东站", "15:56"),
            _it("t1", "火车", 77, date(2026, 12, 8), "铁路电子客票",
                "郑州东站", "晋城东站", "17:37"),
            _it("h1", "住宿", 259, date(2026, 12, 9), "住宿",
                date_text="2026-12-08至2026-12-09"),
        ]
        trip_grouper.group_trips(items, 3)
        _label, members = trip_grouper.build_trip_tree(items)[0]
        assert [m.uid for m in members] == ["t2", "t1", "t3", "t4", "h1"]
        # 地点链条连续，自检不应报交通问题
        issues = audit.audit_items(items)
        assert not any(i.kind == "交通" for i in issues)

    def test_配对票据继承时间紧贴成组(self):
        inv = _it("inv", "网约车", 55.4, date(2026, 12, 8), "发票",
                  paired_uid="stmt")
        stmt = _it("stmt", "网约车", 55.4, date(2026, 12, 8), "行程单",
                   time_str="13:48")
        train = _it("tr", "火车", 255, date(2026, 12, 8), "铁路电子客票",
                    "咸阳北站", "郑州东站", "14:39")
        items = [train, inv, stmt]
        trip_grouper.group_trips(items, 3)
        _label, members = trip_grouper.build_trip_tree(items)[0]
        # 13:48 的滴滴（发票+行程单）在 14:39 火车之前，且发票紧跟行程单
        assert [m.uid for m in members] == ["inv", "stmt", "tr"]


class TestExportPdf:
    """TC-22.3 导出合并 A4 PDF（横竖版/实际大小/顺序）"""

    def _make_pdf(self, path, w, h, text):
        d = fitz.open()
        pg = d.new_page(width=w, height=h)
        pg.insert_textbox(fitz.Rect(20, 20, w - 20, 90), text, fontname="china-s",
                          fontsize=18)
        d.save(path)
        d.close()

    def test_合并顺序与页面尺寸(self, tmp_path):
        a = str(tmp_path / "a.pdf")   # 横版小票（酒店/车票 210x140mm）
        b = str(tmp_path / "b.pdf")   # 竖版 A4（滴滴行程单）
        c = str(tmp_path / "c.pdf")   # 横版 A4（报销单式）
        self._make_pdf(a, 595, 397, "第一张-横版小票")
        self._make_pdf(b, 595, 842, "第二张-竖版行程单")
        self._make_pdf(c, 842, 595, "第三张-横版A4")
        items = []
        for uid, p in (("x1", a), ("x2", b), ("x3", c)):
            it = _it(uid, "其他")
            it.pdf_path = p
            it.final_path = p
            it.include_print = True
            items.append(it)
        out = str(tmp_path / "merged.pdf")
        stats = exportpdf.export_a4_pdf(items, out)
        assert stats["pages"] == 3
        d = fitz.open(out)
        try:
            sizes = [(round(p.rect.width), round(p.rect.height)) for p in d]
            assert sizes[0] == (842, 595)      # 横版 → A4 横向
            assert sizes[1] == (595, 842)      # 竖版 → A4 纵向
            assert sizes[2] == (842, 595)
            t0, t1, t2 = d[0].get_text(), d[1].get_text(), d[2].get_text()
            assert "第一张" in t0 and "第二张" in t1 and "第三张" in t2   # 顺序保留
        finally:
            d.close()

    def test_缺失文件跳过(self, tmp_path):
        it = _it("bad", "其他")
        it.pdf_path = str(tmp_path / "nope.pdf")
        stats = exportpdf.export_a4_pdf([it], str(tmp_path / "m.pdf"))
        assert stats["pages"] == 0 and stats["skipped"] == 1

    @pytest.mark.gui
    def test_界面存在导出入口(self, qapp, tmp_path):
        from PySide6.QtWidgets import QToolButton
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path)
        texts = []
        for b in w.findChildren(QToolButton):
            if b.menu():
                texts += [a.text() for a in b.menu().actions() if a.text()]
        assert any("导出" in t and "PDF" in t for t in texts), texts
        w.close()
