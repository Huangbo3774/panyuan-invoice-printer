# -*- coding: utf-8 -*-
"""TC-7 GUI 离屏测试：主窗口构建 / 列表与预览 / 元数据联动 / 会话恢复 / 拖拽同步"""
import os
from datetime import date

import pytest
from PySide6.QtCore import Qt

pytestmark = pytest.mark.gui


@pytest.fixture
def window(qapp, tmp_path, cfg):
    from app.ui.main_window import MainWindow
    w = MainWindow()
    w.output_dir = str(tmp_path / "out")
    yield w
    w.close()


@pytest.fixture
def loaded(window, cfg):
    """装载真实样例数据（同步跑流水线，不用线程）"""
    from app.core import pipeline, trip_grouper
    src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "testdata")
    if not os.path.isdir(src):
        pytest.skip("缺少 testdata")
    import shutil
    sample = os.path.join(window.output_dir, "..", "in")
    if not os.path.isdir(sample):
        shutil.copytree(src, sample)
    import glob as g
    for x in g.glob(os.path.join(sample, "*.xlsx")):
        os.remove(x)
    items, errors, stats = pipeline.process_folder(sample, window.output_dir, cfg)
    window.items = items
    trip_grouper.group_trips(items, cfg.get("trip_gap_days", 3))
    window.act_rename_silent()
    window.rebuild_tree()
    return window


class TestMainWindow:
    """TC-7.1 主窗口构建与工具栏"""

    def test_窗口标题(self, window):
        assert "磐远发票批量打印助手" in window.windowTitle()

    def test_工具栏包含核心动作(self, window):
        from PySide6.QtWidgets import QToolBar, QToolButton
        bar = window.findChildren(QToolBar)[0]
        texts = [a.text() for a in bar.actions() if a.text()]
        for b in window.findChildren(QToolButton):      # 拆分按钮：默认动作 + 下拉菜单项
            if b.defaultAction():
                texts.append(b.defaultAction().text())
            if b.menu():
                texts += [a.text() for a in b.menu().actions() if a.text()]
        for need in ("添加文件夹", "添加文件", "手工登记",
                     "一键命名", "生成台账", "发票齐全检查", "打印机设置", "一键打印", "设置"):
            assert any(need in t for t in texts), texts


class TestListPreview:
    """TC-7.2 列表 / 预览 / 元数据"""

    def test_三分段展示(self, loaded):
        assert loaded.tree.topLevelItemCount() == 3
        first = loaded.tree.topLevelItem(0)
        assert "差旅01_0608-0618" in first.text(0)
        assert first.childCount() == 18

    def test_选中加载预览与元数据(self, loaded):
        loaded.tree.setCurrentItem(loaded.tree.topLevelItem(0).child(0))
        assert loaded.current is not None
        pm = loaded.preview.pixmap()
        assert pm is not None and not pm.isNull()
        assert loaded.cmb_cat.currentText() == loaded.current.category

    def test_元数据编辑写回并标记人工(self, loaded):
        loaded.tree.setCurrentItem(loaded.tree.topLevelItem(0).child(0))
        loaded.spin_amount.setValue(123.45)
        assert loaded.current.amount == 123.45
        assert "amount" in loaded.current.manual_fields
        assert loaded.current.edited
        row = loaded.tree.currentItem()
        assert "123.45" in row.text(2)

    def test_打印勾选联动(self, loaded):
        loaded.tree.setCurrentItem(loaded.tree.topLevelItem(0).child(0))
        loaded.chk_print.setChecked(False)
        assert loaded.current.include_print is False


class TestManualAndSession:
    """TC-7.3 手工登记票据 / 会话持久化"""

    def test_手工票据进树与预览占位(self, window):
        from app.core import trip_grouper
        from app.models import InvoiceItem, uid_for
        m = InvoiceItem(uid=uid_for("manual:gui1"), source_path="", kind="manual")
        m.category, m.amount, m.date = "出租车", 20.0, date(2026, 6, 11)
        m.content, m.invoice_form = "出租车票", "纸质发票"
        m.include_print = False
        m.edited = True
        window.items.append(m)
        trip_grouper.group_trips(window.items, 3)
        window.rebuild_tree()
        # 找到并选中手工票据
        found = None
        for ti in range(window.tree.topLevelItemCount()):
            top = window.tree.topLevelItem(ti)
            for ci in range(top.childCount()):
                ch = top.child(ci)
                if ch.data(0, Qt.ItemDataRole.UserRole) == m.uid:
                    found = ch
                    break
            if found:
                break
        assert found is not None
        window.tree.setCurrentItem(found)
        assert window.current.kind == "manual"
        assert "手工" in window.preview.text()

    def test_会话保存与恢复(self, loaded):
        loaded._save_session()
        out = loaded.output_dir
        from app.ui.main_window import MainWindow
        w2 = MainWindow()
        assert len(w2.items) == 34
        assert w2.output_dir == out
        assert w2.current is not None          # 恢复后自动选中第一张
        w2.close()

    def test_清空列表(self, loaded):
        loaded.items = []
        loaded.rebuild_tree()
        assert loaded.tree.topLevelItemCount() == 0
        assert loaded.summary.text().startswith("0 张")


class TestDragSync:
    """TC-7.4 拖拽同步（换段保值 + 顺序）"""

    def test_换段写回并保值(self, loaded):
        from app.core import trip_grouper
        # 取第 2 段的第一张，程序化移动到第 1 段（等效拖拽结果）
        src_parent = loaded.tree.topLevelItem(1)
        child = src_parent.takeChild(0)
        uid = child.data(0, Qt.ItemDataRole.UserRole)   # rebuild 前先取值
        loaded.tree.topLevelItem(0).addChild(child)
        loaded.sync_tree_to_items()
        it = next(i for i in loaded.items if i.uid == uid)
        assert it.trip == 0 and it.trip_manual is True
        # 重新分段（自动）不覆盖手动指定
        trip_grouper.group_trips(loaded.items, 3)
        assert it.trip == 0

    def test_段内顺序写回(self, loaded):
        top = loaded.tree.topLevelItem(0)
        child = top.takeChild(0)
        uid = child.data(0, Qt.ItemDataRole.UserRole)   # rebuild 前先取值
        top.insertChild(2, child)
        loaded.sync_tree_to_items()
        it = next(i for i in loaded.items if i.uid == uid)
        assert it.order == 2
        from app.core import trip_grouper as G
        _l, members = G.build_trip_tree(loaded.items)[0]
        assert members[2].uid == uid
