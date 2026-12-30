# -*- coding: utf-8 -*-
"""从邮箱收取发票附件（IMAP，只读，零第三方依赖）。

设计要点：
- 服务商预设：QQ / 163 / 126 / 自定义 IMAP（SSL 993）。
- 只读：EXAMINE 打开文件夹，BODY.PEEK 取信；不标已读、不删除邮件。
- 先取 BODYSTRUCTURE 判断有无票据附件，再整封取回交给 email 模块解析。
- 增量：记录 UIDVALIDITY + 最后 UID；首次按天数窗口，第二次只收新邮件。
- 去重：附件内容 sha256 索引，跨邮件、跨次运行都不会重复入清单。
- 授权码：Windows DPAPI 加密后存 config.json，明文不落盘、不进日志。
"""
from __future__ import annotations

import base64
import ctypes
import email
import email.policy
import email.utils
import hashlib
import imaplib
import io
import json
import os
import re
import socket
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

PROVIDERS = {
    "qq": {"label": "QQ 邮箱", "host": "imap.qq.com", "port": 993},
    "163": {"label": "163 邮箱", "host": "imap.163.com", "port": 993},
    "126": {"label": "126 邮箱", "host": "imap.126.com", "port": 993},
    "custom": {"label": "其他 IMAP（SSL）", "host": "", "port": 993},
}

ATTACH_EXTS = {".pdf", ".ofd", ".zip", ".rar", ".7z", ".jpg", ".jpeg", ".png"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png"}
INVOICE_HINTS = ("发票", "行程单", "报销", "电子票据", "客票", "订单",
                 "酒店", "出行", "行程", "invoice", "ticket")
MIN_IMAGE_BYTES = 32 * 1024          # 太小的内嵌图片基本是签名 logo
MAX_ATTACH_BYTES = 100 * 1024 * 1024
_IMAP_ID_ARGS = ('("name" "panyuan-invoice-printer" "version" "1.9.0" '
                 '"vendor" "panyuan")')


class MailError(Exception):
    """可读的邮箱错误（UI 直接展示）"""


@dataclass
class Attachment:
    filename: str
    data: bytes
    mime: str = ""
    date: datetime | None = None


@dataclass
class FetchResult:
    messages: int = 0                 # 本次检查的邮件数
    attachments: int = 0              # 新保存的附件数
    duplicates: int = 0               # 内容重复而跳过的附件数
    saved: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    encrypted: list[str] = field(default_factory=list)   # 加密 zip，需手动处理
    cancelled: bool = False


# ---------------------------------------------------------------- DPAPI
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32),
                ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    if sys.platform != "win32":
        raise OSError("DPAPI 仅 Windows 支持")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    bin_ = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    bout = _Blob()
    if protect:
        ok = crypt32.CryptProtectData(
            ctypes.byref(bin_), None, None, None, None, 0, ctypes.byref(bout))
    else:
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(bin_), None, None, None, None, 0, ctypes.byref(bout))
    if not ok:
        raise OSError("DPAPI 加解密失败")
    try:
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        return ctypes.string_at(bout.pbData, bout.cbData)
    finally:
        kernel32.LocalFree(bout.pbData)


def encrypt_auth(code: str) -> str:
    """授权码 → 'dpapi:<base64>'；空串原样返回"""
    if not code:
        return ""
    blob = _dpapi(code.encode("utf-8"), True)
    return "dpapi:" + base64.b64encode(blob).decode("ascii")


def decrypt_auth(token: str) -> str:
    if not token:
        return ""
    if token.startswith("dpapi:"):
        return _dpapi(base64.b64decode(token[6:]), False).decode("utf-8")
    return token                      # 兼容手工写入/旧配置


# ---------------------------------------------------------------- IMAP UTF-7
def imap_utf7_decode(s: str) -> str:
    """RFC 3501 modified UTF-7 → 中文文件夹名（&XfJT0ZAB- 之类）"""
    out, i = [], 0
    while i < len(s):
        if s[i] != "&":
            out.append(s[i])
            i += 1
            continue
        j = s.find("-", i + 1)
        if j < 0:
            out.append(s[i:])
            break
        chunk = s[i + 1:j]
        if not chunk:
            out.append("&")
        else:
            b64 = chunk.replace(",", "/")
            b64 += "=" * (-len(b64) % 4)
            try:
                out.append(base64.b64decode(b64).decode("utf-16-be"))
            except Exception:
                out.append(s[i:j + 1])
        i = j + 1
    return "".join(out)


def imap_utf7_encode(s: str) -> str:
    res: list[str] = []
    buf: list[str] = []

    def flush():
        if buf:
            b64 = base64.b64encode("".join(buf).encode("utf-16-be")).decode("ascii")
            res.append("&" + b64.rstrip("=").replace("/", ",") + "-")
            buf.clear()

    for ch in s:
        if ch == "&":
            flush()
            res.append("&-")
        elif 0x20 <= ord(ch) <= 0x7E:
            flush()
            res.append(ch)
        else:
            buf.append(ch)
    flush()
    return "".join(res)


def _imap_name(folder: str) -> str:
    name = imap_utf7_encode(folder or "INBOX")
    if re.search(r'[^A-Za-z0-9._/\-]', name):
        name = '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return name


# ---------------------------------------------------------------- connect
def open_connection(address: str, auth_code: str, provider: str = "qq",
                    host: str = "", port: int = 993, timeout: float = 30):
    """建立只读用途的 IMAP SSL 连接；失败抛 MailError（人话）。"""
    if not address or not auth_code:
        raise MailError("请先填写邮箱地址和授权码")
    provider = provider if provider in PROVIDERS else "custom"
    host = (host or PROVIDERS[provider]["host"]).strip()
    port = int(port or 993)
    if not host:
        raise MailError("请填写 IMAP 服务器地址")
    try:
        conn = imaplib.IMAP4_SSL(host, port, timeout=timeout)
    except Exception as e:
        raise MailError(
            f"无法连接邮箱服务器 {host}:{port}。\n请检查网络或服务器地址。\n（{e}）")
    try:
        conn.login(address, auth_code)
    except imaplib.IMAP4.error as e:
        try:
            conn.shutdown()
        except Exception:
            pass
        msg = str(e)
        if "unsafe login" in msg.lower():
            raise MailError(
                "邮箱服务器拒绝了登录（Unsafe Login）。163/126 邮箱需要额外的 "
                "IMAP ID 支持；建议改用 QQ 邮箱，或联系邮箱服务商。")
        raise MailError(
            "登录失败：邮箱地址或授权码不正确。\n"
            "QQ 邮箱请填写「授权码」（不是 QQ 密码），并确认已在设置中开启 "
            "IMAP/SMTP 服务。")
    except Exception as e:
        try:
            conn.shutdown()
        except Exception:
            pass
        raise MailError(f"登录邮箱失败：{e}")
    # 163/126 必须先发 IMAP ID，否则 SELECT 会报 Unsafe Login
    if provider in ("163", "126") or "163.com" in host or "126.com" in host:
        _send_imap_id(conn)
    return conn


def _send_imap_id(conn) -> None:
    try:
        imaplib.Commands["ID"] = ("AUTH", "SELECTED")
        typ, dat = conn._simple_command("ID", _IMAP_ID_ARGS)
        conn._untagged_response(typ, dat, "ID")
    except Exception:
        pass                      # QQ 不需要；其他服务器不支持时忽略


def list_folders(conn) -> list[str]:
    """列出可选文件夹（已解码中文名，INBOX 置顶）"""
    typ, data = conn.list()
    if typ != "OK":
        raise MailError("读取邮箱文件夹失败")
    names: list[str] = []
    for raw in data or []:
        if not isinstance(raw, bytes):
            continue
        line = raw.decode("utf-8", "replace")
        m = re.match(r'\((?P<flags>[^)]*)\)\s+(?P<delim>"[^"]*"|NIL)\s+(?P<name>.+)$',
                     line, re.S)
        if not m:
            continue
        flags = m.group("flags").lower()
        if "\\noselect" in flags or "\\nonexistent" in flags:
            continue
        name = m.group("name").strip()
        if name.startswith('"') and name.endswith('"'):
            name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        name = imap_utf7_decode(name)
        if name and name not in names:
            names.append(name)
    names.sort(key=lambda x: (x.upper() != "INBOX", x))
    return names


def test_connection(address: str, auth_code: str, provider: str = "qq",
                    host: str = "", port: int = 993) -> list[str]:
    conn = open_connection(address, auth_code, provider, host, port, timeout=20)
    try:
        return list_folders(conn)
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def connect_from_cfg(cfg, timeout: float = 30):
    """按 config 里的邮箱配置建立连接（授权码自动解密）"""
    address = (cfg.get("mail_address") or "").strip()
    auth = decrypt_auth(cfg.get("mail_auth_enc") or "")
    if not address or not auth:
        raise MailError("邮箱尚未配置：请先填写邮箱地址和授权码。")
    provider = cfg.get("mail_provider") or "qq"
    host = cfg.get("mail_server") or PROVIDERS.get(provider, {}).get("host", "")
    port = int(cfg.get("mail_port") or 993)
    return open_connection(address, auth, provider, host, port, timeout=timeout)


# ---------------------------------------------------------------- index
def default_index_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PanyuanInvoicePrinter", "mail_index.json")


def default_download_dir() -> str:
    home = os.path.expanduser("~")
    docs = os.path.join(home, "Documents")
    if not os.path.isdir(docs):
        docs = home
    return os.path.join(docs, "磐远发票", "邮箱收取")


def load_index(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    if not isinstance(data, dict) or "accounts" not in data:
        data = {"version": 1, "accounts": {}}
    return data


def save_index(path: str, data: dict) -> None:
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        pass


# ---------------------------------------------------------------- 附件解析
def _decode_filename(part) -> str:
    fn = part.get_filename()
    if not fn:
        return ""
    fn = str(fn).strip()
    if isinstance(fn, bytes):
        try:
            parts = email.header.decode_header(fn)
            fn = "".join(p.decode(cs or "utf-8", "replace")
                         if isinstance(p, bytes) else p for p, cs in parts)
        except Exception:
            fn = fn.decode("utf-8", "replace")
    return fn


def _invoiceish(*texts: str) -> bool:
    joined = " ".join(t or "" for t in texts).lower()
    return any(h in joined for h in INVOICE_HINTS)


def _safe_name(name: str, fallback: str) -> str:
    name = os.path.basename((name or "").replace("\\", "/"))
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    if not name:
        name = fallback
    stem, ext = os.path.splitext(name)
    if len(stem) > 110:
        name = stem[:110] + ext
    return name


def _unique_path(folder: str, name: str) -> str:
    base, ext = os.path.splitext(name)
    path = os.path.join(folder, name)
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{base}-{n}{ext}")
        n += 1
    return path


def _zip_encrypted(data: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return any(i.flag_bits & 0x1 for i in z.infolist())
    except Exception:
        return False


def extract_attachments(raw: bytes, fallback_prefix: str = "") -> list[Attachment]:
    """从完整 RFC822 邮件里取出票据附件（PDF/OFD/压缩包/图片）。"""
    try:
        msg = email.message_from_bytes(raw, policy=email.policy.default)
    except Exception:
        return []
    subject = str(msg.get("Subject") or "")
    dt = None
    try:
        d = msg.get("Date")
        if d:
            dt = email.utils.parsedate_to_datetime(str(d))
    except Exception:
        dt = None
    if dt is None:
        dt = datetime.now()
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)

    out: list[Attachment] = []
    for idx, part in enumerate(msg.walk()):
        if part.is_multipart():
            continue
        mime = (part.get_content_type() or "").lower()
        disp = (part.get_content_disposition() or "").lower()
        fn = _decode_filename(part)
        ext = os.path.splitext(fn)[1].lower()
        try:
            data = part.get_payload(decode=True) or b""
        except Exception:
            data = b""
        if not data or len(data) > MAX_ATTACH_BYTES:
            continue

        if ext in ATTACH_EXTS:
            accept = True
        elif mime in ("application/pdf", "application/ofd"):
            accept = True
            ext = ext or ("." + mime.rsplit("/", 1)[-1])
        elif mime in ("application/zip", "application/x-zip-compressed",
                      "application/x-rar-compressed", "application/x-7z-compressed"):
            accept = bool(fn)
            ext = ext or ".zip"
        elif mime.startswith("image/") and ext in IMAGE_EXTS:
            # 内嵌签名图：太小或既非附件名又不像票据，直接跳过
            if len(data) < 8 * 1024:
                continue
            accept = (disp == "attachment" or _invoiceish(fn, subject)
                      or len(data) >= 200 * 1024)
        else:
            accept = False
        if not accept:
            continue

        if not fn:
            fn = f"邮件附件_{dt:%Y%m%d}_{fallback_prefix}_{idx}{ext or '.bin'}"
        fn = _safe_name(fn, f"邮件附件_{dt:%Y%m%d}_{idx}{ext or '.bin'}")
        out.append(Attachment(filename=fn, data=data, mime=mime, date=dt))
    return out


def _looks_like_attachment(raw_bs: bytes) -> bool:
    """BODYSTRUCTURE 里出现票据扩展名/PDF/OFD/ZIP 类型就值得整封取回。"""
    low = raw_bs.lower()
    if re.search(rb'application["\s]+(pdf|ofd|zip|x-zip-compressed|'
                 rb'x-rar-compressed|x-7z-compressed)', low):
        return True
    return bool(re.search(rb'\.(pdf|ofd|zip|rar|7z|jpe?g|png)', low))


# ---------------------------------------------------------------- fetch
def _fetch_bodystructure(conn, uid: int) -> bytes:
    typ, data = conn.uid("FETCH", str(uid), "(BODYSTRUCTURE)")
    chunks = []
    for item in data or []:
        if isinstance(item, tuple):
            chunks.append(item[0] if isinstance(item[0], bytes) else b"")
        elif isinstance(item, bytes):
            chunks.append(item)
    raw = b" ".join(chunks)
    m = re.search(rb"BODYSTRUCTURE\s+\(", raw, re.I)
    return raw[m.start():] if m else raw


def _fetch_full(conn, uid: int) -> bytes:
    typ, data = conn.uid("FETCH", str(uid), "(BODY.PEEK[])")
    for item in data or []:
        if isinstance(item, tuple) and len(item) >= 2 and isinstance(
                item[1], (bytes, bytearray)):
            return bytes(item[1])
    raw = b""
    for item in data or []:
        if isinstance(item, bytes):
            raw += item
    m = re.search(rb"\{(\d+)\}\r?\n", raw)
    if m:
        start = m.end()
        return raw[start:start + int(m.group(1))]
    return b""


def _uidvalidity(conn) -> str:
    try:
        typ, data = conn.response("UIDVALIDITY")
        if typ == "UIDVALIDITY" and data and data[0]:
            return data[0].decode("ascii", "ignore")
    except Exception:
        pass
    return ""


def fetch_attachments(conn, *, address: str, folder: str = "INBOX",
                      days: int = 90, download_dir: str,
                      index_path: str, progress=None,
                      cancel=None) -> FetchResult:
    """收取 folder 内的新邮件附件到 download_dir。

    progress(i, n, msg)；cancel() 返回 True 时尽快停止（已处理的进度会保存）。
    """
    progress = progress or (lambda i, n, m: None)
    cancel = cancel or (lambda: False)
    result = FetchResult()
    os.makedirs(download_dir, exist_ok=True)

    typ, _ = conn.select(_imap_name(folder), readonly=True)
    if typ != "OK":
        raise MailError(f"无法打开邮箱文件夹「{folder}」，请检查是否已在邮箱中创建。")

    uidv = _uidvalidity(conn)
    idx = load_index(index_path)
    state = idx.setdefault("accounts", {}).setdefault(
        f"{address}|{folder}", {})
    seen = dict(state.get("seen") or {})
    last_uid = int(state.get("last_uid") or 0)
    same_validity = bool(uidv) and state.get("uidvalidity") == uidv

    if last_uid and same_validity:
        typ, data = conn.uid("SEARCH", None, "UID", f"{last_uid + 1}:*")
    else:
        last_uid = 0
        since = (date.today() - timedelta(days=max(1, min(int(days), 3650)))
                 ).strftime("%d-%b-%Y")
        typ, data = conn.uid("SEARCH", None, "SINCE", since)
    if typ != "OK":
        raise MailError("读取邮件列表失败（服务器拒绝 SEARCH）。")

    uids: list[int] = []
    for chunk in data or []:
        if isinstance(chunk, bytes):
            uids += [int(x) for x in chunk.split() if x.isdigit()]
    uids = sorted(set(uids))
    if last_uid and same_validity:
        uids = [u for u in uids if u > last_uid]
    result.messages = len(uids)

    processed_uid = last_uid if same_validity else 0
    n = len(uids)
    for i, uid in enumerate(uids, 1):
        if cancel():
            result.cancelled = True
            break
        progress(i - 1, n, f"检查第 {i}/{n} 封邮件…")
        try:
            bs = _fetch_bodystructure(conn, uid)
            if _looks_like_attachment(bs):
                raw = _fetch_full(conn, uid)
                attachments = extract_attachments(raw, fallback_prefix=str(uid))
                for k, att in enumerate(attachments):
                    sha = hashlib.sha256(att.data).hexdigest()
                    if sha in seen:
                        result.duplicates += 1
                        continue
                    month = (att.date or datetime.now()).strftime("%Y-%m")
                    sub = os.path.join(download_dir, month)
                    os.makedirs(sub, exist_ok=True)
                    path = _unique_path(sub, _safe_name(
                        att.filename,
                        f"邮件附件_{datetime.now():%Y%m%d}_{uid}_{k}"))
                    with open(path, "wb") as f:
                        f.write(att.data)
                    seen[sha] = path
                    result.saved.append(path)
                    result.attachments += 1
                    if path.lower().endswith(".zip") and _zip_encrypted(att.data):
                        result.encrypted.append(path)
            processed_uid = uid
        except Exception as e:
            # 不推进 last_uid 越过失败邮件，下次会重试；已下载的靠 sha256 去重
            result.failed.append(f"UID {uid}: {e}")
        state["last_uid"] = processed_uid
        state["uidvalidity"] = uidv
        state["seen"] = seen
        if i % 5 == 0:
            save_index(index_path, idx)

    state["last_uid"] = processed_uid
    state["uidvalidity"] = uidv
    state["seen"] = seen
    save_index(index_path, idx)
    progress(n, n, "完成")
    return result


def friendly_error(exc: Exception) -> str:
    """把底层异常翻译成用户看得懂的一句话（可多行）。"""
    if isinstance(exc, MailError):
        return str(exc)
    if isinstance(exc, imaplib.IMAP4.error):
        msg = str(exc)
        low = msg.lower()
        if "unsafe login" in low:
            return ("邮箱服务器拒绝了登录（Unsafe Login）。建议改用 QQ 邮箱，"
                    "或在邮箱网页端检查 IMAP 设置。")
        if "auth" in low or "login" in low:
            return ("登录失败：邮箱地址或授权码不正确。QQ 邮箱请填「授权码」"
                    "（不是 QQ 密码），并确认已开启 IMAP/SMTP 服务。")
        return f"邮箱操作失败：{msg}"
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "连接邮箱超时，请检查网络后重试。"
    if isinstance(exc, socket.gaierror):
        return "无法解析邮箱服务器地址，请检查网络。"
    if isinstance(exc, OSError):
        return f"网络或文件错误：{exc}"
    return f"邮箱收取失败：{exc}"
