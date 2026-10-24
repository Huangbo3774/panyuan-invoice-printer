# -*- coding: utf-8 -*-
"""TC-19 用户版 PDF 使用说明：三问齐全、无静默截断、构建入包"""
import os

import fitz

from app.docgen import generate_user_manual


class TestUserManual:
    """TC-19.1 生成与内容"""

    def test_生成两页且必答三问(self, tmp_path):
        p = generate_user_manual(str(tmp_path / "m.pdf"), "9.9.9")
        d = fitz.open(p)
        assert len(d) == 2
        text = d[0].get_text() + d[1].get_text()
        for need in ("这是个什么软件", "能帮你解决什么问题", "怎么用？三步搞定",
                     "磐远发票批量打印助手", "白马河", "562163514@qq.com",
                     "陕西西咸新区磐远数智科技事务所", "不联网", "A4"):
            assert need in text, need
        d.close()

    def test_无静默截断_字数下限(self, tmp_path):
        # 之前 bug：insert_textbox 放不下被静默吞掉；字数下限兜底
        p = generate_user_manual(str(tmp_path / "m.pdf"), "9.9.9")
        d = fitz.open(p)
        assert len(d[0].get_text()) > 350
        assert len(d[1].get_text()) > 250
        d.close()

    def test_可重复生成幂等(self, tmp_path):
        a = generate_user_manual(str(tmp_path / "a.pdf"), "1")
        b = generate_user_manual(str(tmp_path / "b.pdf"), "1")
        assert os.path.getsize(a) == os.path.getsize(b)
