# -*- coding: utf-8 -*-
"""TC-28 v1.8.0：/Rotate 页导出修复、按段导出、在线更新器、UI 文案与布局"""
import hashlib
import io
import json
import os
from datetime import date

import fitz
import pytest

from app import config
from app.core import exportpdf, updater
from app.models import InvoiceItem


def _pdf(path, w, h, text, rotate=0):
    d = fitz.open()
    pg = d.new_page(width=w, height=h)
    pg.insert_textbox(fitz.Rect(20, 20, w - 20, 120), text, fontname="china-s", fontsize=16)
    if rotate:
        pg.set_rotation(rotate)
    d.save(path)
    d.close()
    return path


def _item(uid, path, amount=100.0, d=None, include=True, cat="其他", content="发票"):
    it = InvoiceItem(uid=uid, source_path=path, kind="pdf")
    it.pdf_path = path
    it.amount, it.date, it.include_print = amount, d, include
    it.category, it.content = cat, content
    return it


class TestRotateExport:
    """TC-28.1 /Rotate 页导出修复（高速票行程单不再侧倒截断）"""

    def test_旋转90页方向正确且完整(self, tmp_path):
        src = _pdf(str(tmp_path / "rot.pdf"), 595, 842, "通行费电子行程单-旋转页", rotate=90)
        out = str(tmp_path / "m.pdf")
        stats = exportpdf.export_a4_pdf([_item("r", src)], out)
        assert stats["pages"] == 1
        d = fitz.open(out)
        pg = d[0]
        assert (round(pg.rect.width), round(pg.rect.height)) == (842, 595)  # A4 横向
        assert len(pg.get_images()) == 1          # /Rotate 页走位图路径（保留旋转方向）
        # 图像尺寸覆盖居中的完整页面区域（不超界、不裁切）
        info = pg.get_image_info()[0]
        bbox = fitz.Rect(info["bbox"])
        assert bbox.width <= 842 and bbox.height <= 595
        assert bbox.width > 700 and bbox.height > 500       # 基本铺满 A4 横版
        d.close()

    def test_普通页仍走矢量(self, tmp_path):
        src = _pdf(str(tmp_path / "plain.pdf"), 595, 842, "普通竖版发票")
        out = str(tmp_path / "m.pdf")
        exportpdf.export_a4_pdf([_item("p", src)], out)
        d = fitz.open(out)
        assert len(d[0].get_images()) == 0        # 矢量保真
        assert "普通竖版发票" in d[0].get_text()
        d.close()


class TestTripsExport:
    """TC-28.2 按差旅段导出：每段一份 分组名_发票打印文件.pdf"""

    def test_每段一份命名正确(self, tmp_path):
        a = _pdf(str(tmp_path / "a.pdf"), 595, 397, "第一段票")
        b = _pdf(str(tmp_path / "b.pdf"), 595, 397, "第二段票")
        c = _pdf(str(tmp_path / "c.pdf"), 595, 397, "第二段不打印")
        items = [
            _item("a", a, 100, date(2026, 6, 3), content="电子行程单"),
            _item("b", b, 200, date(2026, 7, 10)),
            _item("c", c, 300, date(2026, 7, 10), include=False),
        ]
        from app.core import trip_grouper
        trip_grouper.group_trips(items, 3)
        outdir = str(tmp_path / "out")
        made = exportpdf.export_trips_pdfs(items, outdir)
        names = sorted(os.path.basename(p) for p in made)
        assert names == ["差旅01_0603-0603_发票打印文件.pdf",
                         "差旅02_0710-0710_发票打印文件.pdf"], names
        d2 = fitz.open(made[1])
        assert len(d2) == 1                       # 不参与打印的 c 不进 PDF
        assert "第二段票" in d2[0].get_text()
        d2.close()

    def test_自定义分组名进文件名(self, tmp_path):
        a = _pdf(str(tmp_path / "a.pdf"), 595, 397, "票")
        items = [_item("a", a, 100, date(2026, 6, 3))]
        from app.core import trip_grouper
        trip_grouper.group_trips(items, 3)
        made = exportpdf.export_trips_pdfs(items, str(tmp_path / "o"),
                                           trip_labels={0: "六月广州出差"})
        assert os.path.basename(made[0]) == "六月广州出差_发票打印文件.pdf"


class _FakeResp:
    def __init__(self, data: bytes):
        self._buf = io.BytesIO(data)

    def read(self, n=-1):
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestUpdater:
    """TC-28.3 在线更新器（全部 mock，不触网）"""

    def test_版本号按数字逐段比较(self):
        assert updater.is_newer("1.10.0", "1.9.0") is True
        assert updater.is_newer("1.8.0", "1.7.0") is True
        assert updater.is_newer("1.8.0", "1.8.0") is False
        assert updater.is_newer("1.7.9", "1.8.0") is False
        assert updater._ver("v1.10.2") == (1, 10, 2)

    def test_检查失败静默返回None(self, monkeypatch):
        def boom(*a, **k):
            raise OSError("offline")
        monkeypatch.setattr(updater.urllib.request, "urlopen", boom)
        assert updater.check_latest(timeout=1) is None

    def test_检查到新版与同版(self, monkeypatch):
        meta = {"version": "9.9.9", "url": "http://x/a.zip", "sha256": "0" * 64,
                "size": 3, "notes": "测试"}
        monkeypatch.setattr(updater.urllib.request, "urlopen",
                            lambda *a, **k: _FakeResp(json.dumps(meta).encode()))
        got = updater.check_latest()
        assert got and got["version"] == "9.9.9"
        # 同版本（=当前版本）→ None
        same = dict(meta, version=config.APP_VERSION)
        monkeypatch.setattr(updater.urllib.request, "urlopen",
                            lambda *a, **k: _FakeResp(json.dumps(same).encode()))
        assert updater.check_latest() is None

    def test_下载校验sha256失败(self, tmp_path, monkeypatch):
        monkeypatch.setattr(updater, "_base_dir", lambda: str(tmp_path))
        meta = {"version": "9.9.9", "url": "http://x/a.zip",
                "sha256": "f" * 64, "size": 5}
        monkeypatch.setattr(updater.urllib.request, "urlopen",
                            lambda *a, **k: _FakeResp(b"hello"))
        with pytest.raises(IOError):
            updater.download(meta)
        assert not os.path.exists(str(tmp_path / "updates" / "panjuan-v9.9.9.zip"))

    def test_下载成功写pending(self, tmp_path, monkeypatch):
        monkeypatch.setattr(updater, "_base_dir", lambda: str(tmp_path))
        data = b"%PDF-fake-update"
        meta = {"version": "9.9.9", "url": "http://x/a.zip",
                "sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
                "notes": "修复一大堆"}
        monkeypatch.setattr(updater.urllib.request, "urlopen",
                            lambda *a, **k: _FakeResp(data))
        prog_calls = []
        zp = updater.download(meta, progress=lambda d, t: prog_calls.append((d, t)))
        assert os.path.isfile(zp)
        assert prog_calls
        pend = updater.pending_update()
        assert pend and pend["version"] == "9.9.9" and pend["zip"] == zp
        updater.clear_pending()
        assert updater.pending_update() is None

    def test_非冻结环境下不执行替换(self):
        assert updater.apply_update("whatever.zip") is False

    def test_配置含自动更新开关(self):
        assert config.DEFAULT_CONFIG.get("auto_update") is True


@pytest.mark.gui
class TestUiV18:
    """TC-28.4 v1.8.0 UI：左右等宽 / 新文案 / 设置开关 / 关于页检查更新"""

    def test_左右工作区默认等宽(self, qapp, tmp_path):
        from PySide6.QtWidgets import QSplitter
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path)
        w.resize(1200, 800)
        w.show()
        qapp.processEvents()
        sp = w.findChildren(QSplitter)[0]
        sizes = sp.sizes()
        assert len(sizes) == 2
        assert abs(sizes[0] - sizes[1]) <= max(12, int(sum(sizes) * 0.02)), sizes
        w.close()

    def test_新按钮与菜单文案(self, qapp, tmp_path):
        from PySide6.QtWidgets import QToolBar, QToolButton
        from app.ui.main_window import MainWindow
        w = MainWindow()
        w.output_dir = str(tmp_path)
        bar = w.findChildren(QToolBar)[0]
        texts = [a.text() for a in bar.actions() if a.text()]
        assert "打印机设置" in texts and "发票齐全检查" in texts
        assert "自检" not in texts and "打印机" not in texts
        menu_texts = []
        for b in w.findChildren(QToolButton):
            if b.menu():
                menu_texts += [a.text() for a in b.menu().actions() if a.text()]
        joined = " | ".join(menu_texts)
        assert "手动选择打印机" in joined
        assert "打印选中的文件" in joined
        assert "打印文件夹里的文件" in joined
        assert "导出选中差旅的 PDF" in joined
        assert "导出文件夹的合并 PDF" in joined
        assert "不进清单" not in joined               # 行话已清除
        w.close()

    def test_设置含自动更新开关_关于含检查更新(self, qapp, tmp_path, cfg):
        from app.ui.about_dialog import AboutDialog
        from app.ui.settings_dialog import SettingsDialog
        s = SettingsDialog(cfg)
        assert s.chk_auto_update.isChecked()
        s.close()
        a = AboutDialog()
        assert hasattr(a, "b_upd") and "检查更新" in a.b_upd.text()
        a.close()
