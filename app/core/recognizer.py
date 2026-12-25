# -*- coding: utf-8 -*-
"""信息识别：从 PDF 文本层 / OCR 文本中解析 金额、日期、销售方、出发到达地"""
from __future__ import annotations

import os
import re
from datetime import date, datetime

import fitz

_ocr_engine = None


def get_ocr():
    global _ocr_engine
    if _ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr_engine = RapidOCR()
    return _ocr_engine


def _normalize(text: str) -> str:
    """NFKC 归一化：发票 PDF 里常见的康熙部首/兼容字形（电⼦→电子、
    ⽇期→日期）统一成标准字符，否则关键词与日期正则全部失配。"""
    import unicodedata
    return unicodedata.normalize("NFKC", text)


def extract_pdf_text(pdf_path: str) -> str:
    doc = fitz.open(pdf_path)
    try:
        return _normalize("\n".join(page.get_text() for page in doc))
    finally:
        doc.close()


def ocr_pdf(pdf_path: str, dpi: int = 220) -> str:
    """整本 OCR（用于无文本层的 PDF / 图片转出的 PDF）"""
    ocr = get_ocr()
    doc = fitz.open(pdf_path)
    lines = []
    try:
        for page in doc:
            pix = page.get_pixmap(dpi=dpi)
            tmp = pdf_path + f".ocr_{len(lines)}.png"
            pix.save(tmp)
            try:
                result, _ = ocr(tmp)
                if result:
                    lines.extend(str(r[1]) for r in result)
            finally:
                os.remove(tmp)
    finally:
        doc.close()
    return _normalize("\n".join(lines))


# ---------------------------------------------------------------- 金额
_MONEY = r"([\d,]+(?:\.\d{1,2})?)"
_CN_DIGIT = {"零": 0, "壹": 1, "贰": 2, "叁": 3, "肆": 4, "伍": 5,
             "陆": 6, "柒": 7, "捌": 8, "玖": 9}
_CN_UNIT = {"拾": 10, "佰": 100, "仟": 1000}


def _cn_amount(s: str) -> float | None:
    """中文大写金额 → 数值：捌拾捌圆肆角整 → 88.40"""
    total = 0.0
    section = 0
    num = 0
    frac = 0.0
    int_done = False
    for ch in s:
        if ch in _CN_DIGIT:
            num = _CN_DIGIT[ch]
        elif ch in _CN_UNIT:
            section += (num or 1) * _CN_UNIT[ch]
            num = 0
        elif ch == "万":
            section = (section + num) * 10000
            total += section
            section = 0
            num = 0
        elif ch in "圆元":
            total += section + num
            section = 0
            num = 0
            int_done = True
        elif ch == "角":
            frac += (num or 0) * 0.1
            num = 0
            int_done = True
        elif ch == "分":
            frac += (num or 0) * 0.01
            num = 0
            int_done = True
    if not int_done:
        return None
    return round(total + frac, 2)


def _to_f(s: str) -> float:
    return float(s.replace(",", ""))


def parse_amount(text: str, filename: str, category: str, content: str) -> float | None:
    t = text.replace("\u3000", " ")
    # 1) 航空行程单：CNY 序列最后一个为合计
    if category == "飞机":
        cny = re.findall(r"CNY\s*" + _MONEY, t)
        if cny:
            return _to_f(cny[-1])
    # 2) 行程单：合计88.40元
    m = re.search(r"合计\s*" + _MONEY + r"\s*元", t)
    if m:
        return _to_f(m.group(1))
    # 3) 铁路客票：票价：￥66.00
    m = re.search(r"票价[：:\s]*[¥￥]?\s*" + _MONEY, t)
    if m:
        return _to_f(m.group(1))
    # 4) 价税合计大写（数电发票最稳定信号：捌拾捌圆肆角整 / 柒佰柒拾壹圆捌角壹分）
    for cn in re.findall(r"[零壹贰叁肆伍陆柒捌玖拾佰仟万亿圆元整角分]{4,}", t):
        v = _cn_amount(cn)
        if v and 0.01 <= v <= 10_000_000:
            return v
    # 5) ¥ 金额组：单值可能是税额（大写缺失时用），两值=金额+税额求和，多值=末位合计
    ys = re.findall(r"[¥￥]\s*" + _MONEY, t)
    if len(ys) == 2:
        return round(_to_f(ys[0]) + _to_f(ys[1]), 2)
    if len(ys) > 2:
        return _to_f(ys[-1])
    if len(ys) == 1:
        return _to_f(ys[0])
    # 6) 文件名兜底：xxx元 / _771.81_
    m = (re.search(r"(\d+(?:\.\d{1,2})?)\s*元", filename)
         or re.search(r"[_\s](\d{2,7}\.\d{2})[_\s]", filename))
    if m:
        return _to_f(m.group(1))
    return None


# ---------------------------------------------------------------- 日期
def _d(y, m, d) -> date | None:
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


_DATE_CN = r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日"
_DATE_ISO = r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})"


def _first_date(t: str) -> date | None:
    m = re.search(_DATE_CN, t) or re.search(_DATE_ISO, t)
    return _d(m.group(1), m.group(2), m.group(3)) if m else None


def parse_date(text: str, filename: str, category: str) -> tuple[date | None, str]:
    """返回 (业务发生日期, 原始日期文本)。
    优先级：文本中的服务日期（乘车/乘机/入住/差旅时间）> 文件名日期
    （用户手工命名常含服务日期）> 开票日期。"""
    t = text.replace("\u3000", " ")
    date_text = ""

    def _issue_year() -> int | None:
        m = (re.search(r"开票日期[:：]?\s*" + _DATE_CN, t)
             or re.search(r"开票日期[:：]?\s*" + _DATE_ISO, t)
             or re.search(r"填开日期[:：]?\s*" + _DATE_CN, t))
        return int(m.group(1)) if m else None

    # --- 文本中的服务日期信号 ---
    # 住宿区间 2026/6/8-2026/6/11
    m = re.search(r"((?:20\d{2})[./年-]\d{1,2}[./月-]\d{1,2}日?)\s*[-—~至到]{1,3}\s*((?:20\d{2})?[./年-]?\d{1,2}[./月-]\d{1,2}日?)", t)
    if not m and category == "住宿":
        m = re.search(r"((?:20\d{2})[./年-]\d{1,2}[./月-]\d{1,2}日?)\s*[-—~至到]{1,3}\s*((?:20\d{2})?[./年-]?\d{1,2}[./月-]\d{1,2}日?)", filename)
    if m and category == "住宿":
        date_text = f"{m.group(1)}-{m.group(2)}"
        mm = re.search(_DATE_CN, m.group(1)) or re.search(_DATE_ISO, m.group(1))
        if mm:
            return _d(mm.group(1), mm.group(2), mm.group(3)), date_text

    # 住宿"入离日期:6-8至6-11"（年从开票日期推）
    if category == "住宿":
        m = re.search(r"入离日期[:：]?\s*(\d{1,2})[-/.月](\d{1,2})[日至到~-]{1,3}(\d{1,2})[-/.月](\d{1,2})", t + " " + filename)
        if not m:  # 文件名里的"6-12至6-18,共6天"型区间
            m = re.search(r"(\d{1,2})[-/.月](\d{1,2})[日至到~-]{1,3}(\d{1,2})[-/.月](\d{1,2})", filename)
        if m:
            y = _issue_year() or date.today().year
            d1 = _d(y, m.group(1), m.group(2))
            if d1:
                return d1, f"{m.group(1)}-{m.group(2)}至{m.group(3)}-{m.group(4)}"

    # 报销单上的差旅时间
    m = re.search(r"差旅时间[:：]?\s*" + _DATE_ISO, t)
    if m:
        return _d(m.group(1), m.group(2), m.group(3)), ""

    # 退票费/改签费：业务时间 = 被退/被改的原航段日期（不是开票日期！）
    if re.search(r"退票手续|退票费|改签手续|改签费", t):
        # ① 航司备注里的原客票信息：ET票号:xxx 姓名 出发-到达 2026-11-27
        m = re.search(r"ET\s*票号[:：]?\s*\w+[^\n]{0,40}?(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})", t)
        if m:
            d1 = _d(m.group(1), m.group(2), m.group(3))
            if d1:
                return d1, ""
        # ② 明确标注的原日期字段
        m = re.search(r"(?:原航班日期|原乘机日期|原出行日期|原乘车日期|原日期|退票日期|改签日期)"
                      r"[:：]?\s*" + _DATE_CN, t)
        if m:
            return _d(m.group(1), m.group(2), m.group(3)), ""
        m = re.search(r"(?:原航班日期|原乘机日期|原出行日期|原乘车日期|原日期|退票日期|改签日期)"
                      r"[:：]?\s*" + _DATE_ISO, t)
        if m:
            return _d(m.group(1), m.group(2), m.group(3)), ""
        # ③ 备注区（备 注 之后）里的第一个日期
        m_备注 = re.search(r"备\s*注(.{0,300})", t, re.S)
        if m_备注:
            d1 = _first_date(m_备注.group(1))
            if d1:
                return d1, ""

    if category in ("火车", "高铁"):
        m = re.search(_DATE_CN + r"\s*\d{1,2}[:：]\d{2}\s*开", t)   # 乘车时间 xx:xx开
        if m:
            return _d(m.group(1), m.group(2), m.group(3)), ""
        d1 = _first_date(t)
        if d1:
            return d1, ""
    if category in ("网约车", "出租车"):
        m = re.search(r"行程起止日期[:：]?\s*" + _DATE_ISO, t)
        if m:
            return _d(m.group(1), m.group(2), m.group(3)), ""
    if category == "飞机":
        # 行程单正文里第一个日期通常是乘机日期
        d1 = _first_date(t)
        if d1:
            return d1, ""

    # --- 文件名日期（用户命名习惯：2026-06-11 / 260609 / 6月11日 / 7-20至7-24）---
    m = re.search(r"(20\d{2})[-._年](\d{1,2})[-._月](\d{1,2})", filename) \
        or re.search(r"(?:^|[^0-9])(20\d{2})(\d{2})(\d{2})(?=[^0-9]|$)", filename) \
        or re.search(r"(?:^|[^0-9])(2[0-9])(\d{2})(\d{2})(?=[^0-9]|$)", filename)
    if m:
        y = m.group(1) if len(m.group(1)) == 4 else "20" + m.group(1)
        return _d(y, m.group(2), m.group(3)), ""

    # 文件名"6月11日" / "8-13至8-15"（年份从开票日期推，推不出用当前年）
    base_year = _issue_year() or date.today().year
    m = re.search(r"(\d{1,2})月(\d{1,2})日", filename) \
        or re.search(r"(?:^|[^0-9])(\d{1,2})-(\d{1,2})(?:[^0-9]|$)", filename)
    if m:
        d1 = _d(base_year, m.group(1), m.group(2))
        if d1:
            return d1, ""

    # --- 开票日期 ---
    m = (re.search(r"开票日期[:：]?\s*" + _DATE_CN, t)
         or re.search(r"开票日期[:：]?\s*" + _DATE_ISO, t)
         or re.search(r"填开日期[:：]?\s*" + _DATE_CN, t)
         or re.search(r"填开日期[:：]?\s*" + _DATE_ISO, t)
         or re.search(r"发票日期[:：]?\s*" + _DATE_CN, t))
    if m:
        return _d(m.group(1), m.group(2), m.group(3)), ""
    d1 = _first_date(t)
    if d1:
        return d1, ""
    return None, ""


# ---------------------------------------------------------------- 销售方
def parse_seller(text: str, category: str = "") -> str:
    """数电票文本流标签与值分离、购买方在前销售方在后：
    收集"公司"形态 token 取最后一个；航空行程单直接匹配航空公司名。"""
    t = text.replace("\u3000", " ")
    if category == "飞机":
        m = re.search(r"([\u4e00-\u9fa5]{2,10}航空[\u4e00-\u9fa5]{0,6}(?:股份有限公司|有限责任公司))", t)
        if m:
            return m.group(1)
    tokens = re.findall(r"([\u4e00-\u9fa5]{2,15}(?:股份有限公司|有限责任公司|有限公司))", t)
    tokens = [x for x in tokens if "监制" not in x]
    no_bank = [x for x in tokens if "银行" not in x]   # 备注里的开户行不算销售方
    tokens = no_bank or tokens
    if len(tokens) >= 2:
        return tokens[-1]
    if tokens:
        return tokens[0]
    m = re.search(r"([\u4e00-\u9fa5]{2,12}(?:酒店|宾馆)[\u4e00-\u9fa5]*公司)", t)
    if m:
        return m.group(1)
    return ""


# ---------------------------------------------------------------- 出发/到达
def parse_route(text: str, category: str) -> tuple[str, str]:
    t = text.replace("\u3000", " ")
    if category == "飞机":
        m = re.search(r"自[：:]\s*[A-Z0-9]{2,4}\s*([\u4e00-\u9fa5]{2,6})\s*至[：:]\s*[A-Z0-9]{2,4}\s*([\u4e00-\u9fa5]{2,6})", t)
        if m:
            return m.group(1), m.group(2)
    if category in ("火车", "高铁"):
        m = re.search(r"([\u4e00-\u9fa5]{2,8}站)\s+([\u4e00-\u9fa5]{2,8}站)\s+[A-Z]{1,2}\d+", t)
        if m:
            return m.group(1), m.group(2)
    if category in ("网约车", "出租车"):
        m = re.search(r"(?:快车|专车|出租车|拼车|优步|豪华车|六座专车|经济型).{0,40}?([\u4e00-\u9fa5A-Za-z0-9]{2,20})\|([\u4e00-\u9fa5A-Za-z0-9]{2,20})", t)
        if m:
            return m.group(1), m.group(2)
    return "", ""


def parse_time(text: str, category: str) -> str:
    """发车/起飞/上车时间 HH:MM（同一天多段交通排序用）"""
    t = text.replace("\u3000", " ")
    if category in ("火车", "高铁"):
        m = re.search(r"\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*(\d{1,2})[:：](\d{2})\s*开", t)
        if m:
            return f"{int(m.group(1)):02d}:{m.group(2)}"
    if category == "飞机":
        m = re.search(r"\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s+(\d{1,2})[:：](\d{2})", t)
        if m:
            return f"{int(m.group(1)):02d}:{m.group(2)}"
    if category in ("网约车", "出租车"):
        m = re.search(r"\d{1,2}-\d{1,2}\s*(\d{1,2})[:：](\d{2})", t)
        if m:
            return f"{int(m.group(1)):02d}:{m.group(2)}"
    return ""


# ---------------------------------------------------------------- 票据内容
def parse_content(text: str, filename: str, category: str, seller: str) -> str:
    t = text.replace("\u3000", " ")
    # 退票费/改签费（航司/铁路开的手续费专票，先定性）
    if re.search(r"退票手续|退票费|退票手续费", t):
        return "退票费"
    if re.search(r"改签手续|改签费|改签手续费", t):
        return "改签费"
    if re.search(r"航空运输电子客票行程单|电子客票行程单|行程单.*航空|航空.*行程单", t + filename):
        return "电子行程单" if category == "飞机" else "行程单"
    if re.search(r"铁路电子客票|铁路客票", t + filename):
        return "铁路电子客票"
    if category == "飞机":
        return "电子行程单"
    if category in ("火车", "高铁"):
        return "铁路电子客票"
    # 【铁律】判断"发票 vs 行程单"只看正文，不看文件名——
    # 文件可能被人工或历史版本误命名（发票叫…-行程单），若信文件名会自我强化错误。
    # 正文含"价税合计/发票号码"即为发票铁证，优先于任何"行程单"字样。
    has_invoice_evidence = bool(re.search(r"价税合计|发票号码", t))
    if category in ("网约车", "出租车"):
        if has_invoice_evidence:
            return "发票"
        if re.search(r"DIDI\s*TRAVEL|TRIP\s*TABLE|行程起止日期", t, re.I):
            return "行程单"
        return "行程单" if "行程单" in t else "发票"
    if category == "住宿":
        return seller or "住宿"
    if category == "过路费":
        # 高速票的"行程单"本身也是发票格式（正文含价税合计），只能按"行程单"字样
        # （文件名/正文）区分——这是过路费独有的历史约定，网约车不适用此规则
        return "通行费行程单" if re.search(r"行程单", t + filename) else "通行费发票"
    if re.search(r"报销单", t + filename):
        return "报销单"
    return "发票"
