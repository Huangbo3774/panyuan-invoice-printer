# -*- coding: utf-8 -*-
"""TC-13 子进程静默化：所有控制台命令调用不得弹出黑框
背景：net view / sc 等控制台程序从窗口程序调用时会闪黑框，用户反感。
规则：app/ 内所有 subprocess 调用必须带 creationflags=CREATE_NO_WINDOW，
或调用的是 GUI 子系统程序（explorer）。"""
import os
from glob import glob

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _iter_subprocess_calls(src: str):
    """产出每个 subprocess 调用的完整片段（跨行、括号配平）"""
    for kw in ("subprocess.run(", "subprocess.Popen(", "subprocess.check_call("):
        start = 0
        while True:
            i = src.find(kw, start)
            if i < 0:
                break
            depth = 0
            j = i + len(kw) - 1
            while j < len(src):
                if src[j] == "(":
                    depth += 1
                elif src[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            yield src[i:j + 1]
            start = j


class TestNoBlackWindow:
    """TC-13.1 静态审计：app/ 内 subprocess 调用一律静默"""

    def test_全部调用带不弹窗标志(self):
        offenders = []
        for path in glob(os.path.join(ROOT, "app", "**", "*.py"), recursive=True):
            src = open(path, encoding="utf-8").read()
            for call in _iter_subprocess_calls(src):
                if "creationflags" in call:
                    continue
                if '"explorer"' in call or "'explorer'" in call:
                    continue    # GUI 子系统程序，不会产生控制台
                offenders.append(f"{os.path.relpath(path, ROOT)}: {call[:70]}...")
        assert not offenders, "以下调用会弹黑框：\n" + "\n".join(offenders)

    def test_printers模块使用统一静默封装(self):
        from app.core import printers
        src = open(printers.__file__, encoding="utf-8").read()
        assert "CREATE_NO_WINDOW" in src
        assert "_run_hidden" in src

    def test_静默执行助手_可用(self):
        from app.core.printers import _run_hidden
        r = _run_hidden(["cmd", "/c", "echo", "hello-spooler"])
        assert r.returncode == 0
        assert "hello-spooler" in r.stdout

    def test_局域网扫描_不异常(self):
        from app.core.printers import discover_network_printers
        result = discover_network_printers(timeout_each=1)
        assert isinstance(result, list)   # 家用网络多半为空，只要不崩即可
