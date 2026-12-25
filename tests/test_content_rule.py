# -*- coding: utf-8 -*-
"""TC-25 发票/行程单判定铁律：只看正文，发票铁证优先于文件名"""
import os
from datetime import date

import pytest

from app.core import pairing, recognizer, renamer
from app.models import InvoiceItem, uid_for

DIDI_INVOICE = """电子发票(普通发票)
旅客运输服务
发票号码: 26117000001978721048
开票日期: 2026年12月10日
名称: 北京某某科技有限公司
名称: 北京滴滴出行科技有限公司
价税合计(小写) ¥111.78
"""
DIDI_STMT = """页码:1/1
滴滴出行-行程单
DIDI TRAVEL - TRIP TABLE
申请日期:2026-12-10
行程起止日期: 2026-11-24 至 2026-11-27
共2笔行程, 合计111.78元
1 快车 11-24 09:11 咸阳市 白马河路|宜必思酒店 24.7 48.88
"""


class TestContentRule:
    """TC-25.1 发票 vs 行程单：正文为准，文件名不可信"""

    def test_发票文件名含行程单仍判发票(self):
        # 本 bug 现场：发票被误命名为"…-行程单.pdf"，重识别不能跟着文件名走
        c = recognizer.parse_content(DIDI_INVOICE, "20261210-111.78元-网约车-行程单.pdf",
                                     "网约车", "")
        assert c == "发票"

    def test_行程单文件名含发票仍判行程单(self):
        c = recognizer.parse_content(DIDI_STMT, "滴滴电子发票 (1).pdf", "网约车", "")
        assert c == "行程单"

    def test_正文含行程单字样但发票铁证优先(self):
        t = DIDI_INVOICE + "\n行程单信息见附件"
        assert recognizer.parse_content(t, "x.pdf", "网约车", "") == "发票"

    def test_普通滴滴发票判发票(self):
        assert recognizer.parse_content(DIDI_INVOICE, "滴滴电子发票.pdf", "网约车", "") == "发票"

    def test_过路费保留文件名约定(self):
        # 高速票的行程单本身也是发票格式（含价税合计），只能按"行程单"字样区分
        t = "电子发票(普通发票) 通行费 价税合计 ¥23.00"
        assert recognizer.parse_content(t, "23元高速票行程单.pdf", "过路费", "") == "通行费行程单"
        assert recognizer.parse_content(t, "23元高速票.pdf", "过路费", "") == "通行费发票"


class TestMisnamedRepair:
    """TC-25.2 已错名发票的修复链路：重识别→配对→改名回"发票" """

    def test_错名发票重识别后改名纠正(self, tmp_path):
        p = tmp_path / "20261210-111.78元-网约车-行程单.pdf"
        p.write_text(DIDI_INVOICE, encoding="utf-8")
        it = InvoiceItem(uid=uid_for(str(p)), source_path=str(p), kind="pdf")
        it.category, it.amount, it.date = "网约车", 111.78, date(2026, 12, 10)
        it.content, it.invoice_form = "发票", "电子发票"
        # 模拟"重新识别本张"：内容判定修正
        it.content = recognizer.parse_content(DIDI_INVOICE, os.path.basename(p),
                                              "网约车", "")
        assert it.content == "发票"
        stats = renamer.rename_sources([it], "{date}-{amount}元-{category}-{content}")
        assert stats["renamed"] == 1
        assert os.path.basename(it.source_path) == "20261210-111.78元-网约车-发票.pdf"

    def test_错名发票与行程单正确配对(self, tmp_path):
        inv_p = tmp_path / "20261210-111.78元-网约车-行程单.pdf"   # 内容=发票
        inv_p.write_text(DIDI_INVOICE, encoding="utf-8")
        st_p = tmp_path / "滴滴出行行程单.pdf"
        st_p.write_text(DIDI_STMT, encoding="utf-8")
        inv = InvoiceItem(uid=uid_for(str(inv_p)), source_path=str(inv_p), kind="pdf")
        inv.category, inv.amount, inv.date = "网约车", 111.78, date(2026, 12, 10)
        inv.content = recognizer.parse_content(DIDI_INVOICE, inv_p.name, "网约车", "")
        st = InvoiceItem(uid=uid_for(str(st_p)), source_path=str(st_p), kind="pdf")
        st.category, st.amount, st.date = "网约车", 111.78, date(2026, 11, 24)
        st.content = recognizer.parse_content(DIDI_STMT, st_p.name, "网约车", "")
        stats = pairing.pair_network_ride([inv, st])
        assert stats["paired"] == 1
        assert inv.content == "发票" and st.content == "行程单"
        assert inv.date == date(2026, 11, 24)      # 发票采用行程真实时间
