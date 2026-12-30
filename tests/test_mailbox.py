# -*- coding: utf-8 -*-
"""TC-29 邮箱收取：IMAP 附件抓取 / 增量 / 去重 / DPAPI / UI 入口（全部 mock，不触网）"""
import hashlib
import imaplib
import io
import json
import os
import zipfile
from datetime import datetime, timezone

import pytest
from email.message import EmailMessage
from email.utils import format_datetime

from app import config
from app.core import mailbox


PDF = b"%PDF-1.4\nfake invoice for test\n%%EOF"


def _raw_mail(attachments, subject="电子发票", dt=datetime(2026, 12, 20, 10, 0,
                                                          tzinfo=timezone.utc)):
    msg = EmailMessage()
    msg["From"] = "invoice@example.com"
    msg["To"] = "me@qq.com"
    msg["Subject"] = subject
    msg["Date"] = format_datetime(dt)
    msg.set_content("发票见附件。")
    for name, data, subtype in attachments:
        msg.add_attachment(data, maintype="application", subtype=subtype,
                           filename=name)
    return msg.as_bytes()


def _zip_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("发票.pdf", PDF)
    return buf.getvalue()


class FakeConn:
    """最小 IMAP 连接替身：只实现本模块用到的命令"""

    def __init__(self, messages: dict, attachment_uids=None,
                 uidvalidity=b"100"):
        self.messages = messages
        self.attachment_uids = set(
            messages if attachment_uids is None else attachment_uids)
        self.uidvalidity = uidvalidity
        self.search_calls = []
        self.selected = None
        self.readonly = False
        self.logged_out = False

    def select(self, name, readonly=False):
        self.selected, self.readonly = name, readonly
        return "OK", [str(len(self.messages)).encode()]

    def response(self, key):
        if key.upper() == "UIDVALIDITY":
            return "UIDVALIDITY", [self.uidvalidity]
        return None, [None]

    def uid(self, command, *args):
        cmd = command.upper()
        if cmd == "SEARCH":
            self.search_calls.append(args)
            if "UID" in args:
                start = int(args[args.index("UID") + 1].split(":")[0])
                uids = [u for u in sorted(self.messages) if u >= start]
            else:
                uids = sorted(self.messages)
            return "OK", [b" ".join(str(u).encode() for u in uids)]
        if cmd == "FETCH":
            uid = int(args[0])
            spec = args[1] if len(args) > 1 else ""
            raw = self.messages[uid]
            if "BODYSTRUCTURE" in spec:
                if uid in self.attachment_uids:
                    return "OK", [(
                        b'%d (UID %d BODYSTRUCTURE (("TEXT" "PLAIN" '
                        b'("CHARSET" "UTF-8") NIL NIL "7BIT" 5 1 NIL NIL NIL NIL)'
                        b'("APPLICATION" "PDF" ("NAME" "f.pdf") NIL NIL '
                        b'"BASE64" 100 NIL ("attachment" ("FILENAME" "f.pdf")) '
                        b'NIL NIL) "MIXED" ("BOUNDARY" "x") NIL NIL NIL))'
                        % (uid, uid))]
                return "OK", [(
                    b'%d (UID %d BODYSTRUCTURE ("TEXT" "PLAIN" '
                    b'("CHARSET" "UTF-8") NIL NIL "7BIT" 5 1 NIL NIL NIL NIL))'
                    % (uid, uid))]
            if "BODY.PEEK[]" in spec:
                return "OK", [(
                    b'%d (UID %d BODY[] {%d}' % (uid, uid, len(raw)), raw), b")"]
        return "NO", [b"unsupported"]

    def logout(self):
        self.logged_out = True


def _fetch(tmp_path, conn, days=30):
    return mailbox.fetch_attachments(
        conn, address="me@qq.com", folder="INBOX", days=days,
        download_dir=str(tmp_path / "mail"),
        index_path=str(tmp_path / "idx.json"))


class TestMailCore:
    """TC-29.1 核心：附件解析 / 落盘 / 增量 / 去重"""

    def test_服务商预设(self):
        assert mailbox.PROVIDERS["qq"]["host"] == "imap.qq.com"
        assert mailbox.PROVIDERS["qq"]["port"] == 993
        assert mailbox.PROVIDERS["163"]["host"] == "imap.163.com"
        assert mailbox.PROVIDERS["126"]["host"] == "imap.126.com"

    def test_授权码DPAPI往返且不存明文(self):
        token = mailbox.encrypt_auth("abcd1234efgh5678")
        assert token.startswith("dpapi:")
        assert "abcd1234efgh5678" not in token
        assert mailbox.decrypt_auth(token) == "abcd1234efgh5678"
        assert mailbox.decrypt_auth("") == ""

    def test_IMAP_UTF7中文文件夹(self):
        for name in ("发票", "发票 2026", "INBOX", "旅行/飞机"):
            assert mailbox.imap_utf7_decode(mailbox.imap_utf7_encode(name)) == name

    def test_附件名清洗与重名(self, tmp_path):
        name = mailbox._safe_name('..\\发票:2026?.pdf', "fallback.pdf")
        assert "/" not in name and "\\" not in name and ":" not in name
        assert name.endswith(".pdf")
        p1 = tmp_path / "a.pdf"
        p1.write_bytes(b"x")
        p2 = mailbox._unique_path(str(tmp_path), "a.pdf")
        assert os.path.basename(p2) == "a-2.pdf"

    def test_从原始邮件提取附件并跳过正文(self):
        raw = _raw_mail([("电子发票.pdf", PDF, "pdf")])
        atts = mailbox.extract_attachments(raw)
        assert len(atts) == 1
        assert atts[0].filename == "电子发票.pdf"
        assert atts[0].data == PDF

    def test_收取落盘按年月分目录(self, tmp_path):
        raw = _raw_mail([("行程单.pdf", PDF, "pdf")])
        conn = FakeConn({7: raw})
        res = _fetch(tmp_path, conn)
        assert conn.readonly is True                 # EXAMINE，只读
        assert res.messages == 1 and res.attachments == 1
        path = res.saved[0]
        assert os.path.basename(path) == "行程单.pdf"
        assert "2026-12" in path                     # 按邮件日期分子目录
        assert open(path, "rb").read() == PDF
        idx = json.load(open(tmp_path / "idx.json", encoding="utf-8"))
        assert idx["accounts"]["me@qq.com|INBOX"]["last_uid"] == 7

    def test_第二次只收新UID且内容去重(self, tmp_path):
        raw1 = _raw_mail([("发票.pdf", PDF, "pdf")])
        raw2 = _raw_mail([("发票.pdf", PDF, "pdf")])
        conn1 = FakeConn({1: raw1})
        _fetch(tmp_path, conn1)
        conn2 = FakeConn({1: raw1, 2: raw2})
        res = _fetch(tmp_path, conn2)
        assert conn2.search_calls[-1] == (None, "UID", "2:*")
        assert res.messages == 1 and res.attachments == 0
        assert res.duplicates == 1                    # 内容相同，跳过

    def test_UIDVALIDITY变化回退按日期(self, tmp_path):
        raw = _raw_mail([("发票.pdf", PDF, "pdf")])
        _fetch(tmp_path, FakeConn({1: raw}, uidvalidity=b"100"))
        conn = FakeConn({1: raw}, uidvalidity=b"200")
        res = _fetch(tmp_path, conn)
        assert any("SINCE" in call for call in conn.search_calls)
        assert res.messages == 1 and res.duplicates == 1

    def test_无附件邮件不整封下载(self, tmp_path):
        raw = _raw_mail([], subject="会议通知")
        conn = FakeConn({3: raw}, attachment_uids=set())
        res = _fetch(tmp_path, conn)
        assert res.messages == 1 and res.attachments == 0
        assert not os.path.isdir(tmp_path / "mail" / "2026-12")

    def test_加密压缩包单独标记(self, tmp_path, monkeypatch):
        monkeypatch.setattr(mailbox, "_zip_encrypted", lambda data: True)
        raw = _raw_mail([("发票.zip", _zip_bytes(), "zip")])
        res = _fetch(tmp_path, FakeConn({1: raw}))
        assert res.attachments == 1
        assert len(res.encrypted) == 1

    def test_取消及时停止(self, tmp_path):
        raws = {i: _raw_mail([("发票.pdf", PDF, "pdf")]) for i in (1, 2, 3)}
        res = mailbox.fetch_attachments(
            FakeConn(raws), address="me@qq.com", folder="INBOX", days=30,
            download_dir=str(tmp_path / "mail"),
            index_path=str(tmp_path / "idx.json"), cancel=lambda: True)
        assert res.cancelled is True
        assert res.attachments == 0
        assert res.messages == 3

    def test_友好错误(self):
        assert "授权码" in mailbox.friendly_error(
            imaplib.IMAP4.error("LOGIN failed"))
        assert mailbox.friendly_error(mailbox.MailError("自定义提示")) == "自定义提示"
        assert "超时" in mailbox.friendly_error(TimeoutError())

    def test_配置键完整(self):
        for key in ("mail_provider", "mail_address", "mail_auth_enc",
                    "mail_folder", "mail_days", "mail_download_dir",
                    "mail_auto_fetch"):
            assert key in config.DEFAULT_CONFIG
        assert config.DEFAULT_CONFIG["mail_auto_fetch"] is False
        assert config.DEFAULT_CONFIG["mail_provider"] == "qq"


@pytest.mark.gui
class TestMailUi:
    """TC-29.2 UI：工具栏入口 / 菜单 / 设置保存"""

    def test_工具栏与菜单入口(self, qapp, cfg):
        from PySide6.QtWidgets import QToolBar, QToolButton
        from app.ui.main_window import MainWindow
        w = MainWindow()
        bar = w.findChildren(QToolBar)[0]
        texts = [a.text() for a in bar.actions() if a.text()]
        menu_texts = []
        for b in w.findChildren(QToolButton):
            if b.menu():
                menu_texts += [a.text() for a in b.menu().actions() if a.text()]
        assert any("邮箱收取" in t for t in texts), texts
        assert any("从邮箱收取发票" in t for t in menu_texts), menu_texts
        assert any("邮箱收取设置" in t for t in menu_texts), menu_texts
        w.close()

    def test_设置对话框保存并加密授权码(self, qapp, cfg, tmp_path):
        from app.ui.mail_dialog import MailDialog
        d = MailDialog(cfg)
        d.edit_addr.setText("me@qq.com")
        d.edit_auth.setText("abcd1234efgh5678")
        d.edit_dir.setText(str(tmp_path / "邮箱收取"))
        d.chk_auto.setChecked(True)
        d._save()
        assert cfg.get("mail_address") == "me@qq.com"
        assert str(cfg.get("mail_auth_enc")).startswith("dpapi:")
        assert cfg.get("mail_download_dir") == str(tmp_path / "邮箱收取")
        assert cfg.get("mail_auto_fetch") is True
        assert cfg.get("mail_folder") == "INBOX"
        assert os.path.isdir(tmp_path / "邮箱收取")
        d.close()

    def test_设置页有邮箱入口(self, qapp, cfg):
        from app.ui.settings_dialog import SettingsDialog
        s = SettingsDialog(cfg)
        assert hasattr(s, "btn_mail")
        assert "邮箱" in s.btn_mail.text()
        s.close()

    def test_启动自动收取默认关(self, qapp, cfg):
        from app.ui.main_window import MainWindow
        w = MainWindow()
        assert cfg.get("mail_auto_fetch") is False
        assert w._mail_ready() is False
        w.close()

    def test_收取完成后自动进入扫描整理(self, qapp, cfg, tmp_path):
        """收下附件后直接接现有扫描链路，左侧清单出现票据"""
        import shutil
        import time
        from app.ui.main_window import MainWindow
        from app.core.mailbox import FetchResult

        src = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "testdata")
        pdfs = [p for p in os.listdir(src) if p.lower().endswith(".pdf")]
        if not pdfs:
            pytest.skip("缺少 testdata")
        mail_dir = tmp_path / "mail"
        mail_dir.mkdir()
        target = mail_dir / pdfs[0]
        shutil.copy2(os.path.join(src, pdfs[0]), target)

        w = MainWindow()
        w.mail_download_dir = str(mail_dir)
        w._mail_done(FetchResult(messages=1, attachments=1,
                                 saved=[str(target)]))
        for _ in range(300):
            qapp.processEvents()
            time.sleep(0.02)
            if w.scan_worker is None or not w.scan_worker.isRunning():
                break
        qapp.processEvents()
        assert len(w.items) >= 1
        w.close()
