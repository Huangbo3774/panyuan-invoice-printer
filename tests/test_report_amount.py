# -*- coding: utf-8 -*-
"""TC-26 汇总报销单特殊处理：金额不重复计入 + 与明细逐段核对"""
from datetime import date

import pytest

from app.core import audit, trip_grouper
from app.models import InvoiceItem


def _it(uid, cat, amount=100.0, d=None, content="发票", include=True):
    it = InvoiceItem(uid=uid, source_path=f"C:/{uid}.pdf", kind="pdf")
    it.category, it.amount, it.date = cat, amount, d
    it.content, it.include_print = content, include
    return it


def _trip_with_report(report_amt, detail_items):
    items = [_it("bx", "其他", report_amt, date(2026, 11, 24), "报销单")] + detail_items
    trip_grouper.group_trips(items, 3)
    return items


class TestAuditReconcile:
    """TC-26.1 报销单金额核对（自检）"""

    def test_金额一致_无告警(self):
        detail = [
            _it("h", "住宿", 940.95, date(2026, 11, 24), "住宿"),
            _it("f", "飞机", 990.0, date(2026, 11, 24), "电子行程单"),
        ]
        items = _trip_with_report(1930.95, detail)
        issues = audit.audit_items(items)
        assert not any(i.kind == "金额" for i in issues)

    def test_金额不一致_提示差额(self):
        detail = [_it("h", "住宿", 940.95, date(2026, 11, 24), "住宿")]
        items = _trip_with_report(1200.00, detail)
        issues = audit.audit_items(items)
        msg = next(i.message for i in issues if i.kind == "金额")
        assert "1,200.00" in msg and "940.95" in msg and "+259.05" in msg

    def test_配对票据不重复计入明细(self):
        # 滴滴发票+行程单同额：明细合计只算一次，报销单金额一致时不应误报
        detail = [
            _it("inv", "网约车", 111.78, date(2026, 11, 24), "发票"),
            _it("st", "网约车", 111.78, date(2026, 11, 24), "行程单"),
        ]
        items = _trip_with_report(111.78, detail)
        issues = audit.audit_items(items)
        assert not any(i.kind == "金额" for i in issues)

    def test_明细多过报销单_反向差额(self):
        detail = [
            _it("a", "火车", 500.0, date(2026, 11, 24), "铁路电子客票"),
            _it("b", "火车", 300.0, date(2026, 11, 25), "铁路电子客票"),
        ]
        items = _trip_with_report(700.0, detail)
        issues = audit.audit_items(items)
        msg = next(i.message for i in issues if i.kind == "金额")
        assert "-100.00" in msg


@pytest.mark.gui
class TestGroupAmount:
    """TC-26.2 段头金额与状态栏合计不含报销单"""

    def test_段头金额排除报销单(self, qapp, tmp_path):
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path)
        detail = [
            _it("h", "住宿", 940.95, date(2026, 11, 24), "住宿"),
            _it("f", "飞机", 990.0, date(2026, 11, 24), "电子行程单"),
        ]
        w.items = _trip_with_report(3406.73, detail)
        w.rebuild_tree()
        assert w.tree.topLevelItem(0).text(2) == "1930.95"      # 不含报销单金额
        w.close()

    def test_状态栏入账合计不含报销单(self, qapp, tmp_path):
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path)
        detail = [
            _it("a", "火车", 300.0, date(2026, 6, 1), "铁路电子客票"),
            _it("inv", "网约车", 111.78, date(2026, 6, 1), "发票"),
            _it("st", "网约车", 111.78, date(2026, 6, 1), "行程单"),
        ]
        w.items = _trip_with_report(1000.0, detail)
        w._refresh_totals()
        txt = w.total_label.text()
        assert "411.78" in txt                                  # 火车300 + 网约车配对后111.78
        assert "1000" not in txt and "1,000" not in txt
        w.close()
