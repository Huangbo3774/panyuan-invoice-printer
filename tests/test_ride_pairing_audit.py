# -*- coding: utf-8 -*-
"""TC-21 本轮三项修复：入口合并 / 网约车配对与真实时间 / 台账自检"""
import os
from datetime import date

import pytest

from app.core import audit, classifier, pairing, recognizer, trip_grouper
from app.models import InvoiceItem, uid_for


def _it(uid, cat, amount=None, d=None, content="发票", origin="", dest="", date_text="", kind="pdf"):
    it = InvoiceItem(uid=uid, source_path=f"C:/{uid}.pdf", kind=kind)
    it.category, it.amount, it.date = cat, amount, d
    it.content, it.origin, it.dest, it.date_text = content, origin, dest, date_text
    return it


class TestNormalize:
    """TC-21.1 NFKC 归一化（康熙部首/兼容字形）"""

    def test_部首归一化(self):
        raw = "电⼦发票（航空运输电⼦客票⾏程单）⽇期 2026年12⽉08⽇"
        n = recognizer._normalize(raw)
        assert "电子发票(航空运输电子客票行程单)" in n   # NFKC 连全角括号一并归一
        assert "2026年12月08日" in n

    def test_归一化后可识别行程单(self):
        raw = "电⼦发票（航空运输电⼦客票⾏程单）合计 CNY 990.00 填开日期：2026年12⽉08⽇"
        t = recognizer._normalize(raw)
        cat, _ = classifier.classify(t, "invoice.pdf")
        assert cat == "飞机"
        d, _dt = recognizer.parse_date(t, "invoice.pdf", "飞机")
        assert d == date(2026, 12, 8)


class TestReimburseVsRide:
    """TC-21.2 滴滴行程报销单不再误判；MCBX 报销单仍不参与打印"""

    def test_滴滴行程报销单归网约车(self):
        text = "滴滴出行-行程单 DIDI TRAVEL - TRIP TABLE 行程起止日期：2026-11-24 至 2026-11-27"
        cat, include = classifier.classify(text, "滴滴出行行程报销单 (1).pdf")
        assert cat == "网约车" and include is True

    def test_MCBX报销单含网约车明细仍是报销单(self):
        text = ("某某科技报销单 报销单号 MCBX-202610-1205 部门 报销类型 差旅报销 "
                "费用明细 科目类型 业务发生时间 金额 差旅费 打车-网约车 2026-06-11 76.40")
        cat, include = classifier.classify(text, "MCBX-202610-1205.pdf")
        assert cat == "其他" and include is True     # 汇总报销单要打印（排每段第一）

    def test_报销单号标记仍识别(self):
        cat, include = classifier.classify("出差报销单 报销单号 BX-001", "任意.pdf")
        assert cat == "其他" and include is True


class TestPairing:
    """TC-21.3 网约车发票↔行程单配对与真实时间"""

    def test_按金额配对并采用行程时间(self):
        inv = _it("inv", "网约车", 111.78, date(2026, 12, 10), "发票")
        stmt = _it("stmt", "网约车", 111.78, date(2026, 11, 24), "行程单",
                   date_text="2026-11-24至2026-11-27")
        stats = pairing.pair_network_ride([inv, stmt])
        assert stats["paired"] == 1
        assert inv.paired_uid == "stmt" and stmt.paired_uid == "inv"
        assert inv.date == date(2026, 11, 24)      # 发票采用行程真实时间
        assert "11-24" in inv.date_text

    def test_金额不同不配对(self):
        inv = _it("i1", "网约车", 88.4, date(2026, 12, 1))
        stmt = _it("s1", "网约车", 99.0, date(2026, 11, 1), "行程单")
        assert pairing.pair_network_ride([inv, stmt])["paired"] == 0
        assert inv.paired_uid == ""

    def test_多张按金额一一对应且编号唯一(self):
        items = [
            _it("i1", "网约车", 55.4, date(2026, 12, 10)),
            _it("i2", "网约车", 90.8, date(2026, 12, 10)),
            _it("s1", "网约车", 55.4, date(2026, 12, 8), "行程单"),
            _it("s2", "网约车", 90.8, date(2026, 10, 2), "行程单"),
            _it("s3", "网约车", 55.4, date(2026, 12, 8), "行程单"),  # 多余行程单
        ]
        stats = pairing.pair_network_ride(items)
        assert stats["paired"] == 2
        assert items[0].paired_uid == "s1" and items[1].paired_uid == "s2"
        assert sum(1 for it in items if it.paired_uid == "i1") == 1   # 一对一
        assert items[4].paired_uid == ""                               # 多余未配对

    def test_出租车也参与配对(self):
        inv = _it("i", "出租车", 20.0, date(2026, 12, 5))
        stmt = _it("s", "出租车", 20.0, date(2026, 12, 3), "行程单")
        assert pairing.pair_network_ride([inv, stmt])["paired"] == 1


class TestAudit:
    """TC-21.4 台账自检：交通闭环 / 连续 / 住宿覆盖"""

    def _trip(self, items):
        trip_grouper.group_trips(items, 3)
        return audit.audit_items(items)

    def test_单程缺返程且无住宿(self):
        items = [
            _it("f1", "飞机", 990, date(2026, 10, 10), "电子行程单",
                origin="西安", dest="广州"),
            _it("h1", "住宿", 300, date(2026, 10, 10), "住宿",
                date_text="2026-10-10至2026-10-13"),
        ]
        issues = self._trip(items)
        kinds = [i.kind for i in issues]
        assert "交通" in kinds
        assert any("缺少返程" in i.message for i in issues)

    def test_闭环完整无交通告警(self):
        items = [
            _it("f1", "飞机", 990, date(2026, 10, 10), "电子行程单",
                origin="西安", dest="广州"),
            _it("f2", "飞机", 990, date(2026, 10, 13), "电子行程单",
                origin="广州", dest="西安"),
            _it("h1", "住宿", 300, date(2026, 10, 10), "住宿",
                date_text="2026-10-10至2026-10-13"),
        ]
        issues = self._trip(items)
        assert not any(i.kind == "交通" for i in issues)

    def test_住宿不足告警(self):
        items = [
            _it("f1", "火车", 500, date(2026, 10, 10), "铁路电子客票",
                origin="西安", dest="广州"),
            _it("f2", "火车", 500, date(2026, 10, 14), "铁路电子客票",
                origin="广州", dest="西安"),
            _it("h1", "住宿", 200, date(2026, 10, 10), "住宿",
                date_text="2026-10-10至2026-10-12"),     # 只 2 晚
        ]
        issues = self._trip(items)
        assert any(i.kind == "住宿" and "疑似缺" in i.message for i in issues)

    def test_行程不连续告警(self):
        items = [
            _it("f1", "火车", 100, date(2026, 10, 10), "铁路电子客票",
                origin="西安", dest="广州"),
            _it("f2", "火车", 100, date(2026, 10, 11), "铁路电子客票",
                origin="北京", dest="上海"),
        ]
        issues = self._trip(items)
        assert any("不连续" in i.message for i in issues)

    def test_全程正常无告警(self):
        items = [
            _it("f1", "火车", 100, date(2026, 10, 10), "铁路电子客票",
                origin="西安", dest="广州"),
            _it("h1", "住宿", 200, date(2026, 10, 10), "住宿",
                date_text="2026-10-10至2026-10-12"),
            _it("f2", "火车", 100, date(2026, 10, 12), "铁路电子客票",
                origin="广州", dest="西安"),
        ]
        assert self._trip(items) == []


@pytest.mark.gui
class TestEntryMerge:
    """TC-21.5 入口合并：默认＝添加文件夹；自检角标"""

    def test_默认动作是添加文件夹(self, qapp, tmp_path):
        from PySide6.QtWidgets import QToolButton
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path)
        btns = [b for b in w.findChildren(QToolButton) if b.defaultAction()]
        folder_btns = [b for b in btns
                       if "添加" in b.defaultAction().text()]
        assert folder_btns, [b.defaultAction().text() for b in btns]
        menu_texts = [a.text() for a in folder_btns[0].menu().actions()]
        assert any("添加文件夹" in t for t in menu_texts)
        assert any("添加文件" in t for t in menu_texts)
        assert any("从邮箱收取发票" in t for t in menu_texts)
        assert any("手工登记" in t for t in menu_texts)
        w.close()

    def test_自检角标更新(self, qapp, tmp_path):
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path)
        w._update_audit_badge(3)
        assert "(3)" in w.action_audit.text()
        w._update_audit_badge(0)
        assert "(0)" not in w.action_audit.text()
        w.close()
