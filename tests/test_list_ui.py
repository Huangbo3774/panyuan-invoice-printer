# -*- coding: utf-8 -*-
"""TC-16 票据清单 ZCode 式分组：彩色图标 / 紧凑列宽 / 搜索筛选 / 分组操作"""
import os
from datetime import date

import pytest
from PySide6.QtCore import Qt

from app.core import trip_grouper
from app.models import InvoiceItem, uid_for


@pytest.mark.gui
class TestListUI:
    """TC-16.1 列宽与显示（用户反馈：打印列浪费空间，文件名列看不全）"""

    @pytest.fixture(scope="class")
    def loaded(self, qapp, tmp_path_factory):
        from app.core import pipeline
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path_factory.mktemp("t16") / "out")
        src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "testdata")
        if not os.path.isdir(src):
            pytest.skip("缺少 testdata")
        import shutil, glob
        sample = str(tmp_path_factory.mktemp("t16") / "in")
        shutil.copytree(src, sample)
        for x in glob.glob(os.path.join(sample, "*.xlsx")):
            os.remove(x)
        items, _e, _s = pipeline.process_folder(sample, w.output_dir, w.cfg)
        w.items = items
        trip_grouper.group_trips(items, 3)
        w.act_rename_silent()
        w.rebuild_tree()
        yield w
        w.close()

    def test_列宽_打印列极窄文件列吃满(self, loaded):
        hdr = loaded.tree.header()
        from PySide6.QtWidgets import QHeaderView
        assert hdr.sectionResizeMode(0) == QHeaderView.ResizeMode.Stretch
        assert [loaded.tree.headerItem().text(i) for i in range(5)] == [
            "文件名", "发票类型", "发票金额", "发生日期", "打印"]
        assert 40 <= hdr.sectionSize(4) <= 52      # 打印列：完整表头 + 勾选框
        assert 72 <= hdr.sectionSize(1) <= 84      # 发票类型
        assert 78 <= hdr.sectionSize(3) <= 90      # 发生日期

    def test_文件名去pdf后缀_日期短格式(self, loaded):
        top = loaded.tree.topLevelItem(0)
        child = top.child(0)
        assert not child.text(0).lower().endswith(".pdf")
        # 日期列 MM-DD（5 字符）而非 yyyy-MM-dd
        import re
        assert re.fullmatch(r"\d{2}-\d{2}", child.text(3)) or child.text(3) == "—"

    def test_彩色图标已设置_类型列仅图标悬浮有字(self, loaded):
        top = loaded.tree.topLevelItem(0)
        assert not top.icon(0).isNull()            # 分组图标
        child = top.child(0)
        assert not child.icon(1).isNull()          # 类型列彩色图标
        assert child.text(1) == ""                 # 不显示文字
        assert child.toolTip(1)                    # 悬浮显示类型名

    def test_搜索过滤_命中显示未命中隐藏(self, loaded):
        w = loaded
        w.edit_search.setText("990")               # 只命中南航 990 行程单
        n_visible = 0
        for ti in range(w.tree.topLevelItemCount()):
            t = w.tree.topLevelItem(ti)
            for ci in range(t.childCount()):
                if not t.child(ci).isHidden():
                    n_visible += 1
        assert 1 <= n_visible <= 2                 # 990 命中 1 张（配对不去重前可能同额）
        w.edit_search.clear()

    def test_类型筛选(self, loaded):
        w = loaded
        w.combo_filter.setCurrentText("住宿")
        byuid = {x.uid: x for x in w.items}
        for ti in range(w.tree.topLevelItemCount()):
            t = w.tree.topLevelItem(ti)
            for ci in range(t.childCount()):
                ch = t.child(ci)
                if not ch.isHidden():
                    it = byuid.get(ch.data(0, Qt.ItemDataRole.UserRole))
                    assert it is not None and it.category == "住宿"
        w.combo_filter.setCurrentIndex(0)

    def test_展开收起全部(self, loaded):
        w = loaded
        w._expand_all(False)
        assert all(not w.tree.topLevelItem(i).isExpanded()
                   for i in range(w.tree.topLevelItemCount()))
        w._expand_all(True)
        assert all(w.tree.topLevelItem(i).isExpanded()
                   for i in range(w.tree.topLevelItemCount()))


class TestGroupOps:
    """TC-16.2 分组操作（重命名/合并/标签贯穿）"""

    def test_自定义分组名贯穿_build_tree(self):
        items = [InvoiceItem(uid="a", source_path="C:/a.pdf"),
                 InvoiceItem(uid="b", source_path="C:/b.pdf")]
        for i, it in enumerate(items):
            it.date = date(2026, 6, i + 1)
        trip_grouper.group_trips(items, 30)
        tree = trip_grouper.build_trip_tree(items, labels={0: "我的六月广州行"})
        assert tree[0][0] == "我的六月广州行"

    def test_重命名分组_会话与命名链路(self, qapp, tmp_path, monkeypatch, cfg):
        from app.ui.main_window import MainWindow
        from PySide6.QtWidgets import QInputDialog
        w = MainWindow()
        w.output_dir = str(tmp_path)
        it = InvoiceItem(uid=uid_for("x"), source_path="C:/x.pdf", kind="pdf")
        it.date = date(2026, 6, 8)
        it.amount = 100.0
        it.pdf_path = ""
        w.items = [it]
        trip_grouper.group_trips(w.items, 3)
        w.rebuild_tree()
        monkeypatch.setattr(QInputDialog, "getText",
                            staticmethod(lambda *a, **k: ("六月广州项目出差", True)))
        w._rename_group(0)
        assert w.trip_labels.get(0) == "六月广州项目出差"
        assert w.tree.topLevelItem(0).text(0) == "六月广州项目出差"
        # 会话往返
        w._save_session()
        w2 = MainWindow()
        assert w2.trip_labels.get(0) == "六月广州项目出差"
        w.close()
        w2.close()

    def test_合并到上一分组(self, qapp, tmp_path, cfg):
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path)
        items = []
        for i, (d, amt) in enumerate([(date(2026, 6, 1), 1.0), (date(2026, 6, 2), 2.0),
                                      (date(2026, 8, 1), 3.0)]):
            it = InvoiceItem(uid=uid_for(f"g{i}"), source_path=f"C:/g{i}.pdf", kind="pdf")
            it.date = d
            it.amount = amt
            items.append(it)
        w.items = items
        trip_grouper.group_trips(items, 3)          # 6月一段 + 8月一段
        w.rebuild_tree()
        assert w.tree.topLevelItemCount() == 2
        w._merge_group_up(1)                        # 8月合并进6月
        assert w.tree.topLevelItemCount() == 1
        assert items[2].trip == 0 and items[2].trip_manual   # 被合并者：手动标记保值
        assert items[0].trip == 0 and not items[0].trip_manual  # 原组员不受影响
        w.close()
