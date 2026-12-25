# -*- coding: utf-8 -*-
"""TC-6 集成测试：真实数据（用户 2026 年 10 月 34 张发票副本）全链路
覆盖：识别数量/分类/金额/日期 → 差旅分段 → 命名归档 → 台账 → 增量与保值。"""
import glob
import os
from datetime import date

import pytest

from app.config import Config
from app.core import ledger, pipeline, renamer, trip_grouper
from app.models import uid_for


@pytest.fixture(scope="module")
def full_run(tmp_path_factory):
    """一次性跑全链路（34 张约 1 分钟），模块内共享"""
    tmp = tmp_path_factory.mktemp("e2e")
    src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "testdata")
    if not os.path.isdir(src):
        pytest.skip("缺少 testdata")
    import shutil
    sample = str(tmp / "in")
    shutil.copytree(src, sample)
    for x in glob.glob(os.path.join(sample, "*.xlsx")):
        os.remove(x)
    out = str(tmp / "out")
    cfg = Config()
    items, errors, stats = pipeline.process_folder(sample, out, cfg)
    trip_grouper.group_trips(items, 3)
    rstats = renamer.apply_renames(items, out, cfg.get("name_template"))
    return {"items": items, "errors": errors, "stats": stats,
            "rstats": rstats, "out": out, "cfg": cfg, "sample": sample}


class TestRecognition:
    """TC-6.1 识别结果（对照用户手工台账核对）"""

    def test_数量与失败数(self, full_run):
        assert full_run["stats"]["new"] == 34
        assert full_run["errors"] == []

    def test_差旅分段与用户台账一致(self, full_run):
        tree = trip_grouper.build_trip_tree(full_run["items"])
        labels = [t for t, _m in tree]
        assert labels == ["差旅01_0608-0618", "差旅02_0720-0724", "差旅03_0813-0818"]

    @pytest.mark.parametrize("kw,amount,count", [
        ("南航_电子行程单", 990, 1),
        ("深航", 1470, 1),
    ])
    def test_航班金额抽检(self, full_run, kw, amount, count):
        flights = [i for i in full_run["items"]
                   if i.category == "飞机" and i.amount == amount]
        assert len(flights) == count

    def test_全部航班金额(self, full_run):
        amounts = sorted(i.amount for i in full_run["items"] if i.category == "飞机")
        assert amounts == [880.0, 990.0, 1190.0, 1280.0, 1310.0, 1470.0]

    def test_住宿金额与区间(self, full_run):
        hotels = {i.seller[:4]: i.amount for i in full_run["items"] if i.category == "住宿"}
        vals = sorted(i.amount for i in full_run["items"] if i.category == "住宿")
        assert vals == [188.0, 313.65, 542.3, 556.3, 771.81, 1083.82, 1402.98]
        bridged = [i for i in full_run["items"]
                   if i.category == "住宿" and i.amount == 1402.98]
        assert bridged[0].date_text             # 6-12至6-18 区间被识别

    def test_火车与过路费(self, full_run):
        trains = sorted(i.amount for i in full_run["items"] if i.category in ("火车", "高铁"))
        tolls = sorted(i.amount for i in full_run["items"] if i.category == "过路费")
        assert trains == [66.0, 73.0]
        # 高速票“发票+行程单”成对：16×1对、23×2对（去/返程）、260 单张
        assert tolls == [16.0, 16.0, 23.0, 23.0, 23.0, 23.0, 260.0]

    def test_网约车金额(self, full_run):
        rides = sorted(i.amount for i in full_run["items"] if i.category == "网约车")
        # 滴滴“发票+行程单”成对：32.3 / 88.4 / 101.4 / 106 各一对 + 260 发票单张
        assert rides == [32.3, 32.3, 88.4, 88.4, 101.4, 101.4, 106.0, 106.0, 260.0]

    def test_报销单默认打印且每组第一(self, full_run):
        bx = [i for i in full_run["items"] if i.content == "报销单"]
        assert len(bx) == 3 and all(i.include_print for i in bx)
        for _label, members in trip_grouper.build_trip_tree(full_run["items"]):
            assert members[0].content == "报销单"      # 每段第一位是汇总报销单

    def test_OFD行程单已转PDF_方向随票面(self, full_run):
        ofds = [i for i in full_run["items"] if i.kind == "ofd"]
        assert len(ofds) == 6
        assert all(os.path.isfile(i.pdf_path) for i in ofds)
        # 各航司声明不同：南航 5 张 A4 竖版（210×297mm），深航 1 张横版票面（230×133.5mm）
        portrait = [i for i in ofds if not i.landscape]
        landscape = [i for i in ofds if i.landscape]
        assert len(portrait) == 5 and len(landscape) == 1


class TestOutputs:
    """TC-6.2 命名归档与台账输出"""

    def test_命名全部成功_格式符合模板(self, full_run):
        assert full_run["rstats"]["ok"] == 34 and full_run["rstats"]["fail"] == 0
        for i in full_run["items"]:
            if i.kind == "manual":
                continue
            base = os.path.basename(i.final_path)
            assert base[0].isdigit() or base.startswith("未识别"), base   # 日期开头
            assert "元-" in base, base                                       # 金额段

    def test_输出目录结构(self, full_run):
        out = full_run["out"]
        dirs = sorted(d for d in os.listdir(out)
                      if os.path.isdir(os.path.join(out, d)) and d != "_temp")
        assert dirs == ["差旅01_0608-0618", "差旅02_0720-0724", "差旅03_0813-0818"]

    def test_台账生成与合计金额(self, full_run):
        xlsx = ledger.generate_ledger(full_run["items"], full_run["out"],
                                      full_run["cfg"].get("subject_map"))
        assert os.path.isfile(xlsx)
        total = sum(i.amount or 0 for i in ledger.dedupe_pairs(full_run["items"]))
        assert total == pytest.approx(13027.96, abs=0.01)   # 含去/返程两笔 23 元

    def test_示例命名(self, full_run):
        names = [os.path.basename(i.final_path) for i in full_run["items"]]
        assert "20260608-990元-飞机-电子行程单.pdf" in names


class TestIncremental:
    """TC-6.3 增量与人工保值"""

    def test_无变化重扫全保留(self, full_run):
        items2, err, stats = pipeline.process_folder(
            full_run["sample"], full_run["out"], full_run["cfg"],
            existing=full_run["items"])
        assert stats["new"] == 0 and stats["updated"] == 0 and stats["kept"] == 34
        assert len(items2) == 34

    def test_人工修改字段保值(self, full_run):
        target = next(i for i in full_run["items"] if i.category in ("火车", "高铁"))
        target.amount, target.date = 555.0, date(2026, 6, 15)
        target.manual_fields |= {"amount", "date"}
        _items3, _err, stats = pipeline.process_folder(
            full_run["sample"], full_run["out"], full_run["cfg"],
            existing=full_run["items"])
        t = next(i for i in _items3 if i.uid == target.uid)
        assert t.amount == 555.0 and t.date == date(2026, 6, 15)

    def test_新增文件被增量吸收(self, full_run, tmp_path):
        import fitz
        import shutil
        extra = os.path.join(full_run["sample"], "新到的发票.pdf")
        doc = fitz.open()
        p = doc.new_page(width=595, height=397)
        p.insert_textbox(fitz.Rect(20, 20, 570, 100),
                         "电子发票（普通发票） 滴滴出行 住宿", fontsize=12)
        doc.save(extra)
        doc.close()
        items4, _err, stats = pipeline.process_folder(
            full_run["sample"], full_run["out"], full_run["cfg"],
            existing=full_run["items"])
        assert stats["new"] == 1 and stats["kept"] == 34
        assert len(items4) == 35
        os.remove(extra)

    def test_会话序列化全量往返(self, full_run):
        from app.models import InvoiceItem
        restored = [InvoiceItem.from_dict(i.to_dict()) for i in full_run["items"]]
        assert len(restored) == 34
        for a, b in zip(full_run["items"], restored):
            assert a.uid == b.uid and a.amount == b.amount
            assert a.trip == b.trip and a.order == b.order
