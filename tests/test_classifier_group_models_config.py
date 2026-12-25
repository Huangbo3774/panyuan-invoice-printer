# -*- coding: utf-8 -*-
"""TC-2 分类器 / 差旅分段 / 模型与配置 单元测试"""
from datetime import date

import pytest

from app.config import Config, DEFAULT_CONFIG
from app.core import classifier as C
from app.core import trip_grouper as G
from app.models import InvoiceItem, uid_for


class TestClassifier:
    """TC-2.1 票种分类规则（先命中先赢）"""

    @pytest.mark.parametrize("text,fn,expect_cat", [
        ("航空运输电子客票行程单 民航发展基金", "a.ofd", "飞机"),
        ("电子发票（铁路电子客票） 乘车日期", "t.pdf", "火车"),
        ("滴滴出行-行程单 共2笔行程", "d.pdf", "网约车"),
        ("出租车发票", "x.pdf", "出租车"),
        ("地铁 乘车码", "x.pdf", "公交地铁"),
        ("住宿服务 酒店客房", "h.pdf", "住宿"),
        ("餐饮服务 餐费", "m.pdf", "餐饮"),
        ("经营租赁*通行费 高速公路", "toll.pdf", "过路费"),
    ])
    def test_categories(self, text, fn, expect_cat):
        cat, include = C.classify(text, fn)
        assert cat == expect_cat and include

    def test_高速票行程单归过路费而非网约车(self):
        cat, _ = C.classify("通行费 行程单", "2026-06-11 23元高速票行程单.pdf")
        assert cat == "过路费"

    def test_报销单默认可打印(self):
        # 报销单是系统填报生成的汇总单，本身就要打印（v1.6.3 用户明确）
        cat, include = C.classify("某某科技报销单 报销单号 MCBX-202610-1205", "MCBX-x.pdf")
        assert cat == "其他" and include is True

    def test_文件名MCBX前缀(self):
        cat, include = C.classify("", "MCBX-202610-1207（差旅）.pdf")
        assert cat == "其他" and include is True

    def test_无特征归其他(self):
        assert C.classify("一张神秘的纸", "x.pdf")[0] == "其他"

    def test_发票形式(self):
        assert C.guess_form("image") == "纸质发票"
        assert C.guess_form("ofd") == "电子发票"


def _item(uid, d, date_text="", trip_manual=False, order=None, trip=-1):
    it = InvoiceItem(uid=uid, source_path=f"C:/x/{uid}.pdf", kind="pdf")
    it.date = d
    it.date_text = date_text
    it.trip_manual = trip_manual
    it.order = order
    it.trip = trip
    return it


class TestTripGrouper:
    """TC-2.2 差旅分段（区间桥接 / 手动保值）"""

    def test_日期间隔切分(self):
        items = [_item("a", date(2026, 6, 1)), _item("b", date(2026, 6, 2)),
                 _item("c", date(2026, 7, 1))]
        G.group_trips(items, gap_days=3)
        assert [i.trip for i in items] == [0, 0, 1]

    def test_住宿区间桥接(self):
        # 6-12 的住宿账单覆盖到 6-18，桥接 6-18 的返程票
        items = [_item("h", date(2026, 6, 12), date_text="6-12至6-18"),
                 _item("f", date(2026, 6, 18))]
        G.group_trips(items, gap_days=3)
        assert items[0].trip == items[1].trip == 0

    def test_带年份区间桥接(self):
        items = [_item("h", date(2026, 6, 8), date_text="2026/6/8-2026/6/11"),
                 _item("f", date(2026, 6, 11))]
        G.group_trips(items, gap_days=3)
        assert items[0].trip == items[1].trip

    def test_无日期归999(self):
        items = [_item("a", date(2026, 6, 1)), _item("x", None)]
        G.group_trips(items, 3)
        assert items[1].trip == 999

    def test_手动段保留且越界收敛(self):
        items = [_item("a", date(2026, 6, 1)),
                 _item("b", date(2026, 8, 1), trip_manual=True, trip=0)]
        G.group_trips(items, 3)   # 自动只有 1 段（a），手动 b 收敛到段 0
        assert items[1].trip == 0 and items[1].trip_manual

    def test_钉住强制开段(self):
        items = [_item("a", date(2026, 6, 1)), _item("b", date(2026, 6, 2)),
                 _item("c", date(2026, 6, 3))]
        G.group_trips(items, gap_days=30, pinned_uids={"b"})
        assert [i.trip for i in items] == [0, 1, 1]

    def test_段内手动排序优先(self):
        items = [_item("a", date(2026, 6, 1)),
                 _item("b", date(2026, 6, 2), order=0),   # 手动排到最前
                 _item("c", date(2026, 6, 3))]
        G.group_trips(items, 30)
        _label, members = G.build_trip_tree(items)[0]
        assert members[0].uid == "b"

    def test_未分组标签(self):
        items = [_item("x", None)]
        G.group_trips(items, 3)
        label, _m = G.build_trip_tree(items)[0]
        assert "未分组" in label


class TestModels:
    """TC-2.3 数据模型"""

    def test_uid按路径稳定(self):
        a = uid_for(r"C:\Data\发票.PDF")
        b = uid_for(r"c:/data/发票.pdf")
        assert a == b and len(a) == 12

    def test_文件变更检测(self, tmp_path):
        f = tmp_path / "x.pdf"
        f.write_bytes(b"12345")
        it = InvoiceItem(uid="u", source_path=str(f))
        import os
        it.src_size, it.src_mtime = os.path.getsize(f), os.path.getmtime(f)
        assert it.file_changed(str(f)) is False
        f.write_bytes(b"1234567890")
        assert it.file_changed(str(f)) is True

    def test_序列化往返(self):
        it = _item("abc", date(2026, 6, 8), "6-8至6-11")
        it.amount = 771.81
        it.manual_fields = {"amount", "date"}
        it.order = 3
        it.trip = 1
        it.printed = True
        it2 = InvoiceItem.from_dict(it.to_dict())
        assert it2.uid == it.uid and it2.amount == it.amount
        assert it2.date == it.date and it2.date_text == it.date_text
        assert it2.manual_fields == it.manual_fields and it2.order == 3
        assert it2.trip == 1 and it2.printed is True

    def test_手工登记无文件(self):
        it = InvoiceItem(uid="m", source_path="", kind="manual")
        assert it.has_file is False
        assert "手工" in it.display_name


class TestConfig:
    """TC-2.4 配置（绿色版 JSON）"""

    def test_默认值(self):
        c = Config()
        assert c.get("trip_gap_days") == 3
        assert c.get("name_template") == "{date}-{amount}元-{category}-{content}"

    def test_保存读取往返(self, tmp_path):
        c = Config()
        c.set("trip_gap_days", 7)
        c.set("printer_name", "HP-XX")
        c.save()
        c2 = Config()
        assert c2.get("trip_gap_days") == 7 and c2.get("printer_name") == "HP-XX"

    def test_未知键被过滤(self, tmp_path):
        # config.json 若被外部写入未知键，加载时应忽略而非崩溃
        c = Config()
        import json
        with open(c.local_path, "w", encoding="utf-8") as f:
            json.dump({"trip_gap_days": 5, "hacker_key": 1}, f)
        c2 = Config()
        assert c2.get("trip_gap_days") == 5
        assert c2.get("hacker_key") is None

    def test_默认配置包含恢复会话所需键(self):
        assert "last_output_dir" in DEFAULT_CONFIG
