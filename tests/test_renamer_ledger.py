# -*- coding: utf-8 -*-
"""TC-3 命名归档 / 台账生成 单元测试（用户人工操作协同是重点）"""
import os
from datetime import date

import pytest

from app.config import Config
from app.core import ledger as L
from app.core import renamer as RN
from app.models import InvoiceItem, uid_for


def _mk(tmp, name="发票", cat="火车", amount=100.0, d=date(2026, 6, 12)):
    """生成一张带真实 PDF 的票据（每张内容唯一，供内容指纹识别）"""
    import fitz
    safe = "".join(ch for ch in name if ch not in '\\/:*?"<>|')
    p = os.path.join(tmp, f"src_{safe}_{amount}.pdf")
    doc = fitz.open()
    page = doc.new_page(width=595, height=397)
    page.insert_textbox(fitz.Rect(20, 20, 570, 100),
                        f"UNIQUE-{safe}-{amount}-{d}", fontsize=14)
    doc.save(p)
    doc.close()
    it = InvoiceItem(uid=uid_for(p), source_path=p, kind="pdf")
    it.pdf_path = p
    it.category = cat
    it.amount = amount
    it.date = d
    it.content = "发票"
    it.pages = 1
    return it


TPL = "{date}-{amount}元-{category}-{content}"


class TestBuildName:
    """TC-3.1 命名模板"""

    def test_标准模板(self):
        it = InvoiceItem(uid="x", source_path="C:/a.pdf")
        it.date, it.amount, it.category, it.content = date(2026, 7, 14), 1099.0, "飞机", "电子行程单"
        assert RN.build_name(it, TPL) == "20260714-1099元-飞机-电子行程单"

    def test_小数金额(self):
        it = InvoiceItem(uid="x", source_path="C:/a.pdf")
        it.date, it.amount, it.category, it.content = date(2026, 7, 14), 36.56, "网约车", "发票"
        assert RN.build_name(it, TPL) == "20260714-36.56元-网约车-发票"

    def test_缺失字段占位(self):
        it = InvoiceItem(uid="x", source_path="C:/a.pdf")
        assert "未识别日期" in RN.build_name(it, TPL)
        assert "未知金额" in RN.build_name(it, TPL)

    def test_非法字符清洗(self):
        assert RN.sanitize('a<b>:/ "|?*b') == "ab b"


class TestRenameFlow:
    """TC-3.2 命名归档与人工操作协同"""

    @pytest.fixture
    def setup(self, tmp_path, cfg):
        out = str(tmp_path / "out")
        os.makedirs(out, exist_ok=True)
        items = [_mk(str(tmp_path), "a", "火车", 73.0, date(2026, 6, 12)),
                 _mk(str(tmp_path), "b", "飞机", 990.0, date(2026, 6, 8))]
        from app.core import trip_grouper as G
        G.group_trips(items, 3)
        stats = RN.apply_renames(items, out, TPL)
        return items, out, stats

    def test_首次归档(self, setup):
        items, out, stats = setup
        assert stats["ok"] == 2
        pdfs = [f for _r, _d, fs in os.walk(out) if "_temp" not in _r
                for f in fs if f.endswith(".pdf")]
        assert any("20260608-990元-飞机-发票.pdf" in f for f in pdfs)
        assert any("20260612-73元-火车-发票.pdf" in f for f in pdfs)

    def test_手动改名后认领_不产生重复(self, setup):
        items, out, _ = setup
        old = items[1].final_path
        new = os.path.join(os.path.dirname(old), "我手工改的名字.pdf")
        os.rename(old, new)
        stats = RN.apply_renames(items, out, TPL)
        assert stats["adopted"] == 1
        assert os.path.basename(items[1].final_path) == "我手工改的名字.pdf"
        # 没有生成重复的标准命名文件
        pdfs = [f for _r, _d, fs in os.walk(out) if "_temp" not in _r
                for f in fs if f.endswith(".pdf")]
        assert len(pdfs) == 2

    def test_删除后自愈(self, setup):
        items, out, _ = setup
        os.remove(items[0].final_path)
        RN.apply_renames(items, out, TPL)
        assert os.path.isfile(items[0].final_path)

    def test_用户自放文件绝不误删(self, setup):
        items, out, _ = setup
        mine = os.path.join(out, "差旅01_0608-0612", "我自己放的文件.pdf")
        os.makedirs(os.path.dirname(mine), exist_ok=True)
        with open(mine, "wb") as f:
            f.write(b"user file")
        RN.apply_renames(items, out, TPL)
        assert os.path.isfile(mine)

    def test_元数据修改后改名就地更新(self, setup):
        items, out, _ = setup
        items[0].amount = 555.0
        old_path = items[0].final_path
        RN.apply_renames(items, out, TPL)
        assert not os.path.exists(old_path)          # 旧文件已清
        assert "555元" in os.path.basename(items[0].final_path)


class TestLedger:
    """TC-3.3 台账生成（格式复刻 + 配对去重）"""

    def _ledger_items(self):
        def mk(cat, amount, d, content="发票", note="", form="电子发票", kind="pdf"):
            it = InvoiceItem(uid=uid_for(f"{cat}{amount}{d}{content}"), source_path="C:/x.pdf", kind=kind)
            it.category, it.amount, it.date = cat, amount, d
            it.content, it.note, it.invoice_form = content, note, form
            return it
        return [
            mk("飞机", 990.0, date(2026, 6, 8), "电子行程单"),
            mk("网约车", 106.0, date(2026, 6, 8), "发票"),
            mk("网约车", 106.0, date(2026, 6, 8), "行程单"),      # 配对应抵消
            mk("过路费", 23.0, date(2026, 6, 11), "通行费发票"),
            mk("过路费", 23.0, date(2026, 6, 11), "通行费行程单"),  # 配对
            mk("过路费", 23.0, date(2026, 6, 11), "通行费发票"),   # 第二对（去程/返程）
            mk("过路费", 23.0, date(2026, 6, 11), "通行费行程单"),
            mk("其他", 5389.79, date(2026, 6, 8), "报销单"),       # 报销单应排除
            mk("住宿", 771.81, date(2026, 6, 8), note=""),
            mk("出租车", 35.0, date(2026, 6, 11), "出租车票",
               note="含过路费", form="纸质发票", kind="manual"),    # 手工登记
            mk("飞机", 1470.0, date(2026, 7, 18), "电子行程单"),   # 第二段
        ]

    def test_配对去重与行数(self):
        rows = L.dedupe_pairs(self._ledger_items())
        # 11 项 − 1 滴滴行程单配对 − 2 高速行程单配对 − 1 报销单 = 7 行
        assert len(rows) == 7
        assert not any(r.content == "报销单" for r in rows)
        assert sum(1 for r in rows if r.category == "过路费") == 2   # 两对保留两行
        assert sum(1 for r in rows if r.category == "网约车") == 1

    def test_台账格式(self, tmp_path, cfg):
        items = self._ledger_items()
        from app.core import trip_grouper as G
        G.group_trips(items, 3)
        path = L.generate_ledger(items, str(tmp_path), cfg.get("subject_map"))
        import openpyxl
        ws = openpyxl.load_workbook(path).active
        headers = [c.value for c in ws[1]][:11]
        assert headers == L.HEADERS
        rows = [[c.value for c in r] for r in ws.iter_rows(min_row=2)]
        nonempty = [r for r in rows if any(v is not None for v in r)]
        # 第一段：飞机/网约车/过路费×2/住宿/手工 = 6 行；空行；第二段 1 行
        assert len(nonempty) == 7
        # 每段序号重排
        assert nonempty[0][0] == 1 and nonempty[6][0] == 1
        # 空行存在于两段之间
        assert any(all(v is None for v in r) for r in rows)
        # 手工票据备注与形式
        manual_row = next(r for r in nonempty if r[2] == "打车-出租车")
        assert manual_row[8] == "含过路费" and manual_row[9] == "纸质发票"
        # 日期单元格为日期类型（非文本）
        from datetime import datetime
        assert isinstance(nonempty[0][4], datetime)

    def test_住宿晚数推算(self):
        assert L._nights("2026/6/8-2026/6/11") == 3
        assert L._nights("6-12至6-18") == 6
        assert L._nights("乱七八糟") is None

    def test_住宿描述(self):
        it = InvoiceItem(uid="h", source_path="C:/h.pdf")
        it.category, it.date = "住宿", date(2026, 6, 8)
        it.seller = "某某酒店管理有限公司"
        it.date_text = "6-8至6-11"
        desc = L._hotel_desc(it)
        assert desc == "某某酒店管理*3晚"
