# -*- coding: utf-8 -*-
"""TC-4 转换器 / 扫描器 单元测试"""
import os
import zipfile

import fitz
import pytest

from app.core import converter, scanner


@pytest.fixture
def png_img(tmp_path):
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 800, 600))
    pix.clear_with(90)
    p = str(tmp_path / "photo.png")
    pix.save(p)
    return p


@pytest.fixture
def real_ofd():
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "testdata", "260609_990.00_中国南方航空股份有限公司.ofd")
    if not os.path.isfile(p):
        pytest.skip("缺少真实 OFD 样例")
    return p


class TestImageToPdf:
    """TC-4.1 图片 → A4 PDF"""

    def test_横图生成横版A4(self, png_img, tmp_path):
        dest = str(tmp_path / "out.pdf")
        warn = converter.convert_to_pdf(png_img, "image", dest)
        doc = fitz.open(dest)
        r = doc[0].rect
        assert r.width > r.height            # 800x600 → 横版 A4
        assert abs(r.width - 842) < 2        # A4 横向
        assert "人工核对" in warn
        doc.close()

    def test_竖图生成竖版A4(self, tmp_path):
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 600, 900))
        pix.clear_with(120)
        p = str(tmp_path / "v.png")
        pix.save(p)
        dest = str(tmp_path / "v.pdf")
        converter.convert_to_pdf(p, "image", dest)
        r = fitz.open(dest)[0].rect
        assert r.height > r.width and abs(r.height - 842) < 2


class TestOfdToPdf:
    """TC-4.2 OFD → PDF（真实南航行程单）"""

    def test_物理尺寸归一化(self, real_ofd, tmp_path):
        dest = str(tmp_path / "ofd.pdf")
        converter.convert_to_pdf(real_ofd, "ofd", dest)
        doc = fitz.open(dest)
        r = doc[0].rect
        # 该 OFD 的 PhysicalBox 为「0 0 210 297」（厂商按毫米直写 A4 竖版）
        w_mm, h_mm = r.width / 72 * 25.4, r.height / 72 * 25.4
        assert w_mm == pytest.approx(210, abs=2)
        assert h_mm == pytest.approx(297, abs=2)
        # 文本层完整（合计 CNY 990.00 可提取）
        assert "CNY" in doc[0].get_text()
        assert "南方航空" in doc[0].get_text()
        doc.close()

    def test_方向标记(self, real_ofd, tmp_path):
        dest = str(tmp_path / "ofd.pdf")
        converter.convert_to_pdf(real_ofd, "ofd", dest)
        pages, landscape = converter.probe_pdf(dest)
        assert pages == 1 and landscape is False   # A4 竖版声明


class TestPdfPass:
    """TC-4.3 PDF 直通与异常"""

    def test_pdf直通(self, tmp_path):
        src = str(tmp_path / "a.pdf")
        doc = fitz.open()
        doc.new_page(width=595, height=842)
        doc.save(src)
        doc.close()
        dest = str(tmp_path / "b.pdf")
        assert converter.convert_to_pdf(src, "pdf", dest) == ""
        assert os.path.getsize(dest) > 0

    def test_不支持类型(self, tmp_path):
        with pytest.raises(ValueError):
            converter.convert_to_pdf("x.docx", "docx", str(tmp_path / "o.pdf"))


class TestScanner:
    """TC-4.4 文件夹扫描与压缩包"""

    def test_扫描识别全部类型(self, tmp_path, png_img):
        (tmp_path / "a.pdf").write_bytes(b"%PDF-1.4 minimal")
        (tmp_path / "b.ofd").write_bytes(b"PK")  # 内容不校验，仅收集
        import shutil
        shutil.copy(png_img, tmp_path / "c.jpg")
        (tmp_path / "note.txt").write_text("ignore")
        (tmp_path / ".hidden").mkdir()
        (tmp_path / ".hidden" / "d.pdf").write_bytes(b"%PDF")
        srcs = scanner.scan_folder(str(tmp_path), str(tmp_path / "_x"))
        kinds = {s.kind for s in srcs}
        assert "pdf" in kinds and "ofd" in kinds and "image" in kinds
        assert all(not s.path.endswith("note.txt") for s in srcs)
        assert all(".hidden" not in s.path for s in srcs)

    def test_跳过_temp输出目录(self, tmp_path):
        (tmp_path / "_temp").mkdir()
        (tmp_path / "_temp" / "x.pdf").write_bytes(b"%PDF")
        (tmp_path / "ok.pdf").write_bytes(b"%PDF")
        srcs = scanner.scan_folder(str(tmp_path), str(tmp_path / "_temp"))
        assert len(srcs) == 1 and srcs[0].path.endswith("ok.pdf")

    def test_解压zip并收集(self, tmp_path):
        inner = tmp_path / "stage"
        inner.mkdir()
        (inner / "发票.pdf").write_bytes(b"%PDF-1.4")
        zpath = tmp_path / "打包.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.write(inner / "发票.pdf", "发票.pdf")
        (inner / "发票.pdf").unlink()      # 只留 zip，避免与解压产物重复
        srcs = scanner.scan_folder(str(tmp_path), str(tmp_path / "_x"))
        pdfs = [s for s in srcs if s.kind == "pdf"]
        assert len(pdfs) == 1 and pdfs[0].archive_origin.endswith("打包.zip")

    def test_空zip报告错误(self, tmp_path):
        zpath = tmp_path / "empty.zip"
        with zipfile.ZipFile(zpath, "w"):
            pass
        srcs = scanner.scan_folder(str(tmp_path), str(tmp_path / "_x"))
        errs = [s for s in srcs if s.kind == "error"]
        assert errs and "未发现发票" in errs[0].error
