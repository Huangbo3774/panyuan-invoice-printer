# -*- coding: utf-8 -*-
"""TC-8 打印机模块安全测试 + TC-9 冻结包（dist exe）端到端测试

TC-8 只测不依赖打印服务的部分；TC-9 需先 build_portable.py 打包，
用 --run-frozen 启用（真实 exe 跑完整 CLI 流水线）。
"""
import glob
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestPrintersModule:
    """TC-8.1 打印服务状态检测（无副作用）"""

    def test_spooler_status_合法值(self):
        from app.core import printers
        assert printers.spooler_status() in {"running", "stopped", "disabled", "unknown"}

    def test_连接路径校验(self):
        from app.core import printers
        err = printers.connect_share("HP-01")   # 非法格式，应直接返回错误而非异常
        assert "格式" in err or "失败" in err

    def test_枚举_服务不可用时给出可处理行为(self):
        from app.core import printers
        if printers.spooler_status() != "running":
            with pytest.raises(Exception):
                printers.list_printers()
        else:
            plist = printers.list_printers()
            assert isinstance(plist, list)


def _exe_path():
    return os.path.join(ROOT, "dist", "磐远发票批量打印助手", "磐远发票批量打印助手.exe")


@pytest.mark.frozen
@pytest.mark.skipif(not os.path.isfile(_exe_path()), reason="尚未打包 dist")
class TestFrozenExe:
    """TC-9.1 冻结包 CLI 端到端（验证打包后 easyofd/OCR/Qt 等依赖完整）"""

    def test_cli全链路(self, tmp_path):
        exe = _exe_path()
        src = os.path.join(ROOT, "testdata")
        sample = tmp_path / "in"
        out = tmp_path / "out"
        import shutil
        shutil.copytree(src, sample)
        for x in glob.glob(str(sample / "*.xlsx")):
            os.remove(x)
        r = subprocess.run([exe, "--cli", str(sample), "--out", str(out)],
                           capture_output=True, timeout=600)
        assert r.returncode == 0, r.stdout[-800:] + r.stderr[-800:]
        # 输出三件套齐全
        dirs = sorted(d for d in os.listdir(out) if
                      os.path.isdir(os.path.join(out, d)) and d != "_temp")
        assert dirs == ["差旅01_0608-0618", "差旅02_0720-0724", "差旅03_0813-0818"]
        xlsx = glob.glob(str(out / "报销台账_*.xlsx"))
        assert len(xlsx) == 1
        n_pdfs = sum(1 for _r, _d, files in os.walk(out)
                     if "_temp" not in _r
                     for f in files if f.endswith(".pdf"))
        assert n_pdfs == 34

    def test_cli退出码_空目录(self, tmp_path):
        exe = _exe_path()
        empty = tmp_path / "empty"
        empty.mkdir()
        r = subprocess.run([exe, "--cli", str(empty), "--out", str(tmp_path / "o2")],
                           capture_output=True, timeout=120)
        assert r.returncode == 0
