# -*- coding: utf-8 -*-
"""TC-5 打印引擎单元测试（离线：不依赖打印服务/不产生打印任务）
覆盖：渲染位图尺寸与行对齐、横竖版判定、旋转兜底、DIB 打包、GDI 涂抹、几何映射。
"""
import ctypes
import sys

import fitz
import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="仅 Windows")


@pytest.fixture
def two_pages(tmp_path):
    """横版票 + 竖版行程单"""
    doc = fitz.open()
    p1 = doc.new_page(width=595, height=397)     # 酒店票式
    p1.insert_textbox(fitz.Rect(20, 20, 570, 100), "LANDSCAPE", fontsize=30)
    p2 = doc.new_page(width=595, height=842)     # 滴滴行程单式
    p2.insert_textbox(fitz.Rect(20, 20, 570, 100), "PORTRAIT", fontsize=30)
    p = str(tmp_path / "t.pdf")
    doc.save(p)
    doc.close()
    d = fitz.open(p)
    yield d
    d.close()


class TestRender:
    """TC-5.1 页面渲染与方向"""

    def test_横版票渲染(self, two_pages):
        from app.core import printing as P
        bits, w, h = P._render_page(two_pages[0], 300, False)
        assert w > h
        assert w == 2480 and h == 1655          # 595x397pt @300dpi
        stride = (w * 3 + 3) & ~3
        assert len(bits) == stride * h          # 行 4 字节对齐

    def test_竖版票渲染(self, two_pages):
        from app.core import printing as P
        bits, w, h = P._render_page(two_pages[1], 300, False)
        assert h > w and w == 2480 and h == 3509

    def test_旋转90度兜底(self, two_pages):
        from app.core import printing as P
        _b, w, h = P._render_page(two_pages[0], 300, True)
        assert w < h                             # 横转竖


class TestDIB:
    """TC-5.2 DIB 打包与 GDI 涂抹（内存 DC，不触发打印）"""

    def test_位图头(self):
        from app.core import printing as P
        bmi = P.BITMAPINFOHEADER()
        assert ctypes.sizeof(bmi) == 40

    def test_stretchdib到内存DC(self, two_pages):
        import win32gui
        import win32ui
        from app.core import printing as P
        src_dc = win32ui.CreateDCFromHandle(win32gui.GetDC(0))
        memdc = src_dc.CreateCompatibleDC()
        bits, w, h = P._render_page(two_pages[0], 150, False)
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(src_dc, w, h)
        memdc.SelectObject(bmp)
        ret = P._stretch_dib(memdc.GetSafeHdc(), bits, w, h, 0, 0, w, h)
        assert ret == h                           # 成功返回拷贝的扫描行数
        memdc.DeleteDC()
        src_dc.DeleteDC()
        win32gui.DeleteObject(bmp.GetHandle())

    def test_测试页生成(self, tmp_path):
        from app.core import printing as P
        p = P.make_test_pdf(str(tmp_path / "test.pdf"))
        d = fitz.open(p)
        assert len(d) == 1 and d[0].rect.height > d[0].rect.width


class TestGeometry:
    """TC-5.3 实际大小映射数学（1pt = dpi/72 px）"""

    def test_A4_600dpi映射(self):
        # 595x842pt → 600dpi 设备像素
        assert round(595 * 600 / 72) == 4958
        assert round(842 * 600 / 72) == 7017

    def test_票面_A5横_300dpi(self):
        # 210x140mm → 595x397pt → @300dpi
        assert round(595 * 300 / 72) == 2479
        assert round(397 * 300 / 72) == 1654
