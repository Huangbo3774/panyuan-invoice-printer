# -*- coding: utf-8 -*-
"""TC-24 报销单置顶可打印 / 退票费改签费识别 / 删除安全铁律"""
import os
from datetime import date

import pytest

from app.core import classifier, recognizer, renamer, trip_grouper
from app.models import InvoiceItem, uid_for

# 真实退票费发票的关键文本（已 NFKC 归一化形态）
REFUND_TEXT = """电子发票(增值税专用发票)
发票号码: 26447000002681664186
开票日期: 2026年12月24日
名称: 北京某某科技有限公司
名称: 中国南方航空股份有限公司
*生产生活服务*退票手续
个 1 277.3584905660377 277.36 6% 16.64
价税合计(大写) 贰佰玖拾肆圆整
(小写) ¥294.00
备 注
购方开户银行:中国建设银行北京中关村软件园支行;    银行账号:11050188380000001879;
销方开户银行:工商银行机场支行;    银行账号:3602065209000097893;
ET票号:7842331999659 黄某 西安-广州 2026-11-27 具体信息验证请登录:http://www.csair.com/
"""


def _it(uid, cat, amount=100.0, d=None, content="发票", origin="", dest="",
        time_str="", date_text="", include=True):
    it = InvoiceItem(uid=uid, source_path=f"C:/{uid}.pdf", kind="pdf")
    it.category, it.amount, it.date = cat, amount, d
    it.content, it.origin, it.dest = content, origin, dest
    it.time_str, it.date_text = time_str, date_text
    it.include_print = include
    return it


class TestRefundFee:
    """TC-24.1 退票费/改签费：业务日期取原航段日期，不落到开票日"""

    def test_退票费全字段(self):
        t = recognizer._normalize(REFUND_TEXT)
        cat, include = classifier.classify(t, "退票费全电发票.pdf")
        assert cat == "其他" and include is True
        assert recognizer.parse_content(t, "x.pdf", cat, "") == "退票费"
        assert recognizer.parse_amount(t, "x.pdf", cat, "") == pytest.approx(294.00)
        assert recognizer.parse_date(t, "x.pdf", cat)[0] == date(2026, 11, 27)  # 原航段日
        assert recognizer.parse_seller(t, cat) == "中国南方航空股份有限公司"

    def test_改签费_原航班日期标注(self):
        t = "改签手续费 原航班日期：2026-11-27 开票日期:2026年12月24日 价税合计 ¥88.00"
        assert recognizer.parse_content(t, "x.pdf", "其他", "") == "改签费"
        assert recognizer.parse_date(t, "x.pdf", "其他")[0] == date(2026, 11, 27)

    def test_退票费无线索_开票日期兜底(self):
        t = "退票手续费 价税合计 ¥10.00 开票日期:2026年12月24日"
        assert recognizer.parse_date(t, "x.pdf", "其他")[0] == date(2026, 12, 24)

    def test_退票费并入原行程段(self):
        items = [
            _it("f1", "飞机", 990, date(2026, 11, 24), "电子行程单", origin="西安", dest="广州"),
            _it("f2", "飞机", 1070, date(2026, 11, 27), "电子行程单", origin="广州", dest="西安"),
            _it("rf", "其他", 294, date(2026, 11, 27), "退票费"),
        ]
        trip_grouper.group_trips(items, 3)
        tree = trip_grouper.build_trip_tree(items)
        assert len(tree) == 1                       # 不会因开票日 12-24 单独成段
        assert {m.uid for m in tree[0][1]} == {"f1", "f2", "rf"}

    def test_行程单小字退票条款不误判(self):
        # 行程单正文可能提及"退票收费条件"，但没有"退票手续/退票费"项目词
        t = "航空运输电子客票行程单 按散客运价使用条件 退票收费按客票规定"
        assert recognizer.parse_content(t, "a.pdf", "飞机", "") == "电子行程单"


class TestReportFirst:
    """TC-24.2 报销单：默认可打印 + 每组排第一"""

    def test_报销单默认参与打印(self):
        cat, include = classifier.classify("某某科技报销单 报销单号 MCBX-202612-1548", "MCBX-x.pdf")
        assert cat == "其他" and include is True

    def test_报销单排组内第一(self):
        items = [
            _it("d1", "网约车", 111.78, date(2026, 11, 24), "发票", time_str="09:00"),
            _it("bx", "其他", 3406.73, date(2026, 11, 24), "报销单", include=True),
            _it("h1", "住宿", 940.95, date(2026, 11, 24), "住宿"),
            _it("f1", "飞机", 990, date(2026, 11, 24), "电子行程单"),
        ]
        trip_grouper.group_trips(items, 3)
        _label, members = trip_grouper.build_trip_tree(items)[0]
        assert members[0].uid == "bx"               # 报销单第一
        # 打印顺序取自该顺序 → 报销单将第一个打印

    def test_手动排序优先于报销单置顶(self):
        items = [
            _it("bx", "其他", 100, date(2026, 6, 1), "报销单"),
            _it("a", "火车", 50, date(2026, 6, 1), "铁路电子客票"),
        ]
        items[1].order = 0                          # 用户手动把它排最前
        trip_grouper.group_trips(items, 3)
        _l, members = trip_grouper.build_trip_tree(items)[0]
        assert members[0].uid == "a"


class TestDeleteGuard:
    """TC-24.3 删除安全铁律：清理逻辑绝不删除输出目录之外/源文件"""

    def test_输出目录之外的文件绝不删除(self, tmp_path):
        out = tmp_path / "out"
        out.mkdir()
        outside = tmp_path / "发票源目录"
        outside.mkdir()
        victim = outside / "重要发票.pdf"
        victim.write_bytes(b"%PDF")
        renamer.save_manifest(str(out), {"old_uid": str(victim)})
        renamer.apply_renames([], str(out), "{date}-{amount}元-{category}-{content}")
        assert victim.exists()                      # 输出目录之外 → 拒绝删除

    def test_源文件即使位于输出目录内也不删除(self, tmp_path):
        out = tmp_path / "out"
        out.mkdir()
        src = out / "源发票.pdf"
        src.write_bytes(b"%PDF-src")
        it = InvoiceItem(uid=uid_for(str(src)), source_path=str(src), kind="pdf")
        it.category, it.amount, it.date = "火车", 66.0, date(2026, 6, 1)
        renamer.save_manifest(str(out), {"some_uid": str(src)})   # 恶意/错误 manifest 指向源文件
        renamer.apply_renames([it], str(out), "{date}-{amount}元-{category}-{content}")
        assert src.exists()                         # 源文件受保护

    def test_正常孤儿清理仍生效(self, tmp_path):
        out = tmp_path / "out"
        folder = out / "差旅01_0601-0601"
        folder.mkdir(parents=True)
        orphan = folder / "旧文件.pdf"
        orphan.write_bytes(b"%PDF-old")
        renamer.save_manifest(str(out), {"dead_uid": str(orphan)})
        stats = renamer.apply_renames([], str(out),
                                      "{date}-{amount}元-{category}-{content}")
        assert not orphan.exists() and stats["cleaned"] == 1
