# -*- coding: utf-8 -*-
"""TC-10 压缩包零依赖解压测试：内置 UnRAR.dll / GBK 中文名 ZIP / 路径穿越防护
背景：目标用户机器普遍没有解压软件，且常见工具（好压/微信传输）打的 ZIP 用
GBK 编码中文文件名；本组测试保证“什么都不装也能正确解开”。"""
import os
import struct
import sys
import zlib

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAR_FIXTURE = os.path.join(ROOT, "testdata_rar", "seektest.rar")

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="UnRAR.dll 仅 Windows")


# ---------------------------------------------------------------- 夹具
def _build_stored_zip(path: str, entries: list[tuple[bytes, bytes]], utf8_flag: bool = False):
    """手写最小 ZIP（STORED），文件名以原始字节写入——
    utf8_flag=False 模拟国内工具的 GBK 名压缩包。"""
    out = bytearray()
    central = bytearray()
    for name_bytes, data in entries:
        crc = zlib.crc32(data) & 0xFFFFFFFF
        flag = 0x0800 if utf8_flag else 0
        off = len(out)
        # 本地文件头：version, flags, method, time, date (5×H) + crc/size (3×I) + name/extra len (2×H)
        out += b"PK\x03\x04" + struct.pack("<HHHHHIIIHH",
                                           20, flag, 0, 0x5A21, 0x5A21, crc,
                                           len(data), len(data),
                                           len(name_bytes), 0)
        out += name_bytes + data
        central += b"PK\x01\x02" + struct.pack("<HHHHHHIIIHHHHHII",
                                               20, 20, flag, 0, 0, 0x5A21, crc,
                                               len(data), len(data),
                                               len(name_bytes), 0, 0, 0, 0, 0, off)
        central += name_bytes
    cd_off = len(out)          # 中央目录起始偏移（追加前先记录）
    out += central
    out += b"PK\x05\x06" + struct.pack("<HHHHIIH", 0, 0, len(entries),
                                       len(entries), len(central), cd_off, 0)
    with open(path, "wb") as f:
        f.write(bytes(out))


@pytest.fixture
def gbk_zip(tmp_path):
    p = tmp_path / "发票包.zip"
    _build_stored_zip(str(p), [("电子发票.pdf".encode("gbk"), b"%PDF-gbk")])
    return str(p)


# ---------------------------------------------------------------- UnRAR.dll
class TestUnrarDll:
    """TC-10.1 内置 UnRAR.dll（随包、无广告、无需安装）"""

    def test_dll可加载且有版本(self):
        from app.core import unrar
        v = unrar.dll_version()
        assert v and v >= 1

    def test_解压真实RAR(self, tmp_path):
        if not os.path.isfile(RAR_FIXTURE):
            pytest.skip("缺少 RAR 样例")
        from app.core import unrar
        files = unrar.extract_rar(RAR_FIXTURE, str(tmp_path))
        assert len(files) >= 2
        for f in files:
            assert os.path.isfile(f)

    @pytest.mark.parametrize("evil", ["../evil.pdf", "..\\..\\evil.pdf",
                                      "..", "a/../../ok.pdf"])
    def test_路径穿越防护(self, tmp_path, evil):
        from app.core import unrar
        with pytest.raises(ValueError):
            unrar.safe_join(str(tmp_path), evil)

    def test_绝对路径收进根内(self, tmp_path):
        from app.core import unrar
        full = unrar.safe_join(str(tmp_path), "/abs/evil.pdf")
        assert full.startswith(str(tmp_path) + os.sep)


# ---------------------------------------------------------------- ZIP 兼容
class TestZipCompat:
    """TC-10.2 ZIP：GBK 中文名 + 穿越防护"""

    def test_GBK中文名还原(self, gbk_zip, tmp_path):
        from app.core import scanner
        scanner._extract_zip(gbk_zip, str(tmp_path / "x"))
        got = os.listdir(tmp_path / "x")
        assert got == ["电子发票.pdf"], got

    def test_UTF8名不受影响(self, tmp_path):
        from app.core import scanner
        p = tmp_path / "u.zip"
        _build_stored_zip(str(p), [("正常名.pdf".encode("utf-8"),
                                    b"%PDF-u")], utf8_flag=True)
        scanner._extract_zip(str(p), str(tmp_path / "x"))
        assert os.listdir(tmp_path / "x") == ["正常名.pdf"]

    def test_穿越路径整包拒绝仍安全(self, tmp_path):
        from app.core import scanner
        p = tmp_path / "evil.zip"
        _build_stored_zip(str(p), [(b"../pwn.pdf", b"%PDF-bad")])
        scanner._extract_zip(str(p), str(tmp_path / "x"))
        # 恶意条目被拒收：目录为空或压根未创建
        xdir = tmp_path / "x"
        assert (not xdir.exists()) or os.listdir(xdir) == []
        assert not (tmp_path / "pwn.pdf").exists()       # 未逃出解压根

    def test_扫描器全链路_GBK包(self, gbk_zip, tmp_path):
        from app.core import scanner
        srcs = scanner.scan_folder(os.path.dirname(gbk_zip),
                                   str(tmp_path / "ex"))
        pdfs = [s for s in srcs if s.kind == "pdf"]
        assert len(pdfs) == 1
        assert pdfs[0].path.endswith("电子发票.pdf")
        assert pdfs[0].archive_origin.endswith("发票包.zip")


# ---------------------------------------------------------------- RAR 全链路
class TestRarFlow:
    """TC-10.3 RAR 全链路（无需用户安装任何软件）"""

    def test_扫描器走完整RAR链路(self, tmp_path):
        """txt-only 的 RAR：证明 DLL 解压链路无崩溃，并给出「无发票」提示"""
        if not os.path.isfile(RAR_FIXTURE):
            pytest.skip("缺少 RAR 样例")
        from app.core import scanner
        srcs = scanner._extract_archive(RAR_FIXTURE, str(tmp_path / "ex"),
                                        lambda m: None)
        assert len(srcs) == 1 and srcs[0].kind == "error"
        assert "未发现发票" in srcs[0].error

    def test_DLL缺失时明确报错不崩溃(self, tmp_path, monkeypatch):
        from app.core import scanner, unrar
        rar = os.path.join(str(tmp_path), "a.rar")
        with open(rar, "wb") as f:
            f.write(b"Rar!\x1a\x07\x00 fake")
        monkeypatch.setattr(unrar, "bundled_dll_path",
                            lambda: str(tmp_path / "nope.dll"))
        monkeypatch.setattr(unrar, "_dll_cache", None)
        monkeypatch.setattr(scanner, "find_7z", lambda: None)
        srcs = scanner._extract_archive(rar, str(tmp_path / "ex"), lambda m: None)
        assert srcs and srcs[0].kind == "error"
        assert "UnRAR" in srcs[0].error or "解压" in srcs[0].error

    def test_坏RAR报错(self, tmp_path, monkeypatch):
        from app.core import scanner, unrar
        if unrar.dll_version() is None:
            pytest.skip("无内置 DLL")
        rar = os.path.join(str(tmp_path), "bad.rar")
        with open(rar, "wb") as f:
            f.write(b"Rar!\x1a\x07\x00 truncated-garbage")
        srcs = scanner._extract_archive(rar, str(tmp_path / "ex"), lambda m: None)
        assert srcs and srcs[0].kind == "error"
