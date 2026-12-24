# -*- coding: utf-8 -*-
"""TC-23 右键删除（分组/源文件·回收站）与一键命名直接改源文件名"""
import os
import shutil
from datetime import date

import pytest

from app.core import renamer
from app.core import filesafe
from app.models import InvoiceItem, uid_for

TPL = "{date}-{amount}元-{category}-{content}"


def _src_item(tmp_path, fname, cat="火车", amount=100.0, d=date(2026, 6, 12),
              content="铁路电子客票"):
    p = os.path.join(str(tmp_path), fname)
    with open(p, "wb") as f:
        f.write(b"%PDF-1.4 src " + fname.encode("utf-8"))
    it = InvoiceItem(uid=uid_for(p), source_path=p, kind="pdf")
    it.category, it.amount, it.date, it.content = cat, amount, d, content
    return it


class TestRecycle:
    """TC-23.1 回收站删除"""

    def test_进回收站而非永久删除(self, tmp_path):
        p = tmp_path / "a.pdf"
        p.write_bytes(b"%PDF")
        assert filesafe.recycle_file(str(p)) is True
        assert not p.exists()

    def test_不存在文件返回False(self, tmp_path):
        assert filesafe.recycle_file(str(tmp_path / "nope.pdf")) is False


class TestDeleteGroupAndSource:
    """TC-23.2 删除分组（仅清单）/ 删除源文件（回收站+清理输出+移出清单）"""

    def _window(self, qapp, tmp_path, monkeypatch, cfg):
        from app.ui.main_window import MainWindow
        from app.core import trip_grouper
        # 隔离回收站调用，避免测试污染用户回收站
        recycled = []

        def fake_recycle(path):
            recycled.append(path)
            try:
                os.remove(path)
            except OSError:
                return False
            return True

        import app.core.filesafe as fs
        monkeypatch.setattr(fs, "recycle_file", fake_recycle)

        w = MainWindow()
        w.output_dir = str(tmp_path / "out")
        a1 = _src_item(tmp_path, "a1.pdf", "飞机", 990, date(2026, 6, 1), "电子行程单")
        a2 = _src_item(tmp_path, "a2.pdf", "火车", 73, date(2026, 6, 2))
        b1 = _src_item(tmp_path, "b1.pdf", "火车", 66, date(2026, 8, 1))
        w.items = [a1, a2, b1]
        trip_grouper.group_trips(w.items, 3)
        w.rebuild_tree()
        return w, recycled

    def test_删除分组源文件仍在(self, qapp, tmp_path, monkeypatch, cfg):
        from PySide6.QtWidgets import QMessageBox
        w, _ = self._window(qapp, tmp_path, monkeypatch, cfg)
        monkeypatch.setattr(QMessageBox, "question",
                            staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
        b1_path = next(m.source_path for m in w.items if m.amount == 66.0)
        w._delete_group(1)
        assert os.path.isfile(b1_path)         # 删组不删源文件
        assert len(w.items) == 2 and w.tree.topLevelItemCount() == 1
        w.close()

    def test_删除源文件_回收站并清理清单(self, qapp, tmp_path, monkeypatch, cfg):
        w, recycled = self._window(qapp, tmp_path, monkeypatch, cfg)
        it = next(m for m in w.items if m.amount == 73.0)
        it.final_path = os.path.join(str(tmp_path), "out_copy.pdf")
        with open(it.final_path, "wb") as f:
            f.write(b"%PDF out")
        w._do_delete_source(it)
        assert it.source_path in recycled
        assert not os.path.exists(it.source_path)
        assert not os.path.exists(it.final_path)   # 已生成输出副本一并清掉
        assert all(x.uid != it.uid for x in w.items)
        assert len(w.items) == 2
        w.close()


class TestRenameSources:
    """TC-23.3 一键命名直接改源文件名"""

    def test_源文件按模板改名且保留扩展名(self, tmp_path):
        it = _src_item(tmp_path, "模糊名字.pdf", "火车", 66.0, date(2026, 6, 12))
        old_dir = os.path.dirname(it.source_path)
        stats = renamer.rename_sources([it], TPL)
        assert stats["renamed"] == 1 and not stats["locked"]
        expect = os.path.join(old_dir, "20260612-66元-火车-铁路电子客票.pdf")
        assert it.source_path == expect and os.path.isfile(expect)
        assert it.uid == uid_for(expect)           # uid 随新路径更新
        assert stats["uid_map"]

    def test_图片源文件保留原扩展名(self, tmp_path):
        it = _src_item(tmp_path, "photo.JPG", "住宿", 188.0, date(2026, 6, 12),
                       content="住宿")
        renamer.rename_sources([it], TPL)
        assert it.source_path.endswith(".jpg")

    def test_同目录重名自动加序号(self, tmp_path):
        a = _src_item(tmp_path, "x1.pdf", "过路费", 23.0, date(2026, 6, 11),
                      content="通行费发票")
        b = _src_item(tmp_path, "x2.pdf", "过路费", 23.0, date(2026, 6, 11),
                      content="通行费发票")
        stats = renamer.rename_sources([a, b], TPL)
        assert stats["renamed"] == 2
        names = [os.path.basename(i.source_path) for i in (a, b)]
        assert len(set(names)) == 2
        assert sum(1 for n in names if n.endswith("-2.pdf")) == 1
        assert all(n.startswith("20260611-23元-过路费") for n in names)

    def test_文件被占用_记录locked且保留原路径(self, tmp_path, monkeypatch):
        it = _src_item(tmp_path, "locked.pdf", "火车", 66.0, date(2026, 6, 12))
        orig = it.source_path

        def boom(a, b):
            raise PermissionError(13, "Access is denied")

        monkeypatch.setattr(os, "rename", boom)
        stats = renamer.rename_sources([it], TPL)
        assert stats["renamed"] == 0 and stats["failed"] == 1
        assert stats["locked"] == ["locked.pdf"]
        assert it.source_path == orig             # 失败不改路径

    def test_配对票据uid联动(self, tmp_path):
        inv = _src_item(tmp_path, "inv.pdf", "网约车", 55.4, date(2026, 12, 8), "发票")
        st = _src_item(tmp_path, "st.pdf", "网约车", 55.4, date(2026, 12, 8), "行程单")
        inv.paired_uid, st.paired_uid = st.uid, inv.uid
        renamer.rename_sources([inv, st], TPL)
        assert inv.paired_uid == st.uid and st.paired_uid == inv.uid

    def test_名字已符合模板则跳过(self, tmp_path):
        it = _src_item(tmp_path, "20260612-66元-火车-铁路电子客票.pdf",
                       "火车", 66.0, date(2026, 6, 12))
        stats = renamer.rename_sources([it], TPL)
        assert stats["renamed"] == 0 and stats["unchanged"] == 1
