# -*- coding: utf-8 -*-
"""台账自检：主动发现「可能缺票」的大宗项，提示用户检查。

检查项（按差旅段）：
1. 交通不连续：上一程到达地 ≠ 下一程出发地（中间缺一段交通）
2. 缺少返程：从 A 出发、最后停在 B ≠ A（没见到回 A 的交通）
3. 住宿不足：行程跨度 N 天，住宿晚数明显不够（或整段无住宿发票）
结果为"疑似缺失"提示，仅供参考，不阻塞任何流程。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..models import InvoiceItem
from .trip_grouper import _interval, build_trip_tree

TRANSPORT_CATS = {"飞机", "火车", "高铁"}
_SUFFIX = re.compile(r"(国际机场|机场|航站楼|T\d+|[东南西北]?站|市)$")


def _city(s: str) -> str:
    """把 机场/车站 名称归一成城市键：西安咸阳T5→西安，广州东站→广州，博罗站→博罗"""
    s = (s or "").strip()
    for _ in range(3):
        s2 = _SUFFIX.sub("", s)
        if s2 == s:
            break
        s = s2
    return s[:3]


def _nights(it: InvoiceItem) -> int:
    """住宿晚数：有区间按区间算，否则按 1 晚"""
    if not it.date_text:
        return 1
    parts = re.split(r"\s*[至到~—]\s*", it.date_text)
    if len(parts) != 2:
        return 1
    import datetime as _dt

    def pd_(s):
        m = re.search(r"(\d{4})[./年-](\d{1,2})[./月-](\d{1,2})", s)
        if not m:
            m2 = re.search(r"(\d{1,2})[-/.月](\d{1,2})", s)
            if not m2:
                return None
            try:
                return _dt.date((it.date or _dt.date.today()).year,
                                int(m2.group(1)), int(m2.group(2)))
            except ValueError:
                return None
        try:
            return _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None

    a, b = pd_(parts[0]), pd_(parts[1])
    if a and b and (b - a).days > 0:
        return (b - a).days
    return 1


@dataclass
class AuditIssue:
    trip_label: str
    kind: str        # 交通 / 住宿
    message: str


def audit_items(items: list[InvoiceItem], trip_labels: dict | None = None) -> list[AuditIssue]:
    issues: list[AuditIssue] = []
    for label, members in build_trip_tree(items, labels=trip_labels):
        if label.startswith("未分组"):
            continue
        dated = [m for m in members if m.date]
        if not dated:
            continue
        # ---------------- 交通：连续性 + 返程闭环 ----------------
        legs = [m for m in members if m.category in TRANSPORT_CATS
                and (_city(m.origin) or _city(m.dest))]
        legs.sort(key=lambda m: (m.date, m.time_str or '99:99', m.source_name))   # 同日按发车时间
        for i in range(len(legs) - 1):
            a, b = legs[i], legs[i + 1]
            da, ob = _city(a.dest), _city(b.origin)
            if da and ob and da != ob:
                issues.append(AuditIssue(
                    label, "交通",
                    f"行程不连续：{b.date} 这程从「{b.origin}」出发，"
                    f"但上一程（{a.date}）目的地是「{a.dest}」，中间疑似缺交通票"))
        if legs:
            first_o, last_d = _city(legs[0].origin), _city(legs[-1].dest)
            if first_o and last_d and first_o != last_d:
                issues.append(AuditIssue(
                    label, "交通",
                    f"缺少返程：从「{legs[0].origin}」出发，最后到达「{legs[-1].dest}」，"
                    f"未见返回「{legs[0].origin}」的交通票"))
        # ---------------- 报销单核对：汇总金额应等于明细合计（防漏票） ----------------
        reports = [m for m in members
                   if (m.content or "") == "报销单" and m.amount is not None]
        if reports:
            from .ledger import dedupe_pairs
            detail = round(sum(m.amount or 0 for m in dedupe_pairs(members)), 2)
            report_total = round(sum(r.amount for r in reports), 2)
            diff = round(report_total - detail, 2)
            if abs(diff) >= 0.01:
                issues.append(AuditIssue(
                    label, "金额",
                    f"报销单金额与明细合计不一致：报销单 ¥{report_total:,.2f}，"
                    f"明细合计 ¥{detail:,.2f}，差 ¥{diff:+,.2f}——"
                    f"请核对是发票缺失，还是有明细未纳入报销单"))
        # ---------------- 住宿：天数覆盖 ----------------
        span_start = min(m.date for m in dated)
        span_end = max(_interval(m)[1] for m in dated)
        span_days = (span_end - span_start).days + 1
        if span_days >= 3:
            hotels = [m for m in members if m.category == "住宿"]
            if not hotels:
                issues.append(AuditIssue(
                    label, "住宿",
                    f"整段 {span_days} 天（{span_start}~{span_end}）未见住宿发票，请确认是否缺票"))
            else:
                got = sum(_nights(h) for h in hotels)
                need = span_days - 1          # 首日入住、末日退房
                if got < need - 1:            # 容忍 1 晚（当天往返等合理情形）
                    issues.append(AuditIssue(
                        label, "住宿",
                        f"住宿可能不足：行程 {span_days} 天应约 {need} 晚，"
                        f"现有 {got} 晚，疑似缺 {need - got} 晚"))
    return issues
