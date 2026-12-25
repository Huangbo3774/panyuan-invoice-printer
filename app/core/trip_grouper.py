# -*- coding: utf-8 -*-
"""差旅分段：按日期区间聚类
- 单张发票是“点”，住宿等有起止区间的票据是“桥”——周结的酒店发票能把
  整段差旅串起来（如 6-12 至 6-18 的账单桥接 6-12 与 6-18 两头的车票）；
- 用户手动指定的段（trip_manual）与段内手动排序（order，拖拽产生）在任何
  重新分段/重新扫描后都保留。"""
from __future__ import annotations

import re
from datetime import date

from ..models import InvoiceItem


def _split_range(s: str) -> list[str]:
    """拆分日期区间两端。'6-12至6-18' 里的 '-' 是日期的一部分，
    只有'至/到/~/—'才一定是区间分隔符；'2026/6/8-2026/6/11' 型才按 '-' 拆。"""
    parts = re.split(r"\s*[至到~—]\s*", s)
    if len(parts) == 2:
        return parts
    if "/" in s or "年" in s:
        return s.split("-", 1)
    return [s]


def _interval(it: InvoiceItem) -> tuple[date, date]:
    """(开始日, 结束日)。date_text 如 '2026/6/8-2026/6/11' 或 '6-12至6-18'
    （无年份时从开始日推年，跨年自动 +1）。"""
    start = it.date
    end = it.date
    if it.date_text and start:
        parts = _split_range(it.date_text)
        if len(parts) == 2:
            b = None
            m = re.search(r"(\d{4})[./年-](\d{1,2})[./月-](\d{1,2})", parts[1])
            if m:
                try:
                    b = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                except ValueError:
                    b = None
            else:
                m2 = re.search(r"(\d{1,2})[-/.月](\d{1,2})", parts[1])
                if m2:
                    for y in (start.year, start.year + 1):
                        try:
                            cand = date(y, int(m2.group(1)), int(m2.group(2)))
                        except ValueError:
                            continue
                        if cand >= start:
                            b = cand
                            break
            if b and b >= start:
                end = b
    if start is None:
        return date(9999, 12, 31), date(9999, 12, 31)
    return start, end or start


def trip_label(index: int, items: list[InvoiceItem]) -> str:
    dated = [it for it in items if it.date]
    if dated:
        lo = min(it.date for it in dated)
        hi = max(_interval(it)[1] for it in dated)
        return f"差旅{index:02d}_{lo.strftime('%m%d')}-{hi.strftime('%m%d')}"
    return f"差旅{index:02d}_日期未识别"


def group_trips(items: list[InvoiceItem], gap_days: int = 3,
                pinned_uids: set[str] | None = None) -> None:
    """就地分配 trip 编号（0 起）。
    自动项：按开始日期升序，与当前段最新结束日间隔 > gap_days 切新段，钉住项强制开段；
    手动项（trip_manual）：保留用户指定的段号（越界时收敛到合法范围）；
    无日期项：999 段。"""
    pinned_uids = pinned_uids or set()
    auto = sorted([it for it in items if it.date is not None and not it.trip_manual],
                  key=lambda it: (it.date, it.source_name))
    manual = [it for it in items if it.trip_manual]
    undated = [it for it in items if it.date is None and not it.trip_manual]

    trip = -1
    max_end: date | None = None
    for it in auto:
        start, end = _interval(it)
        force_new = (max_end is None
                     or (start - max_end).days > gap_days
                     or it.uid in pinned_uids)
        if force_new:
            trip += 1
            max_end = end
        else:
            max_end = max(max_end, end)
        it.trip = trip
    n_trips = trip + 1

    for it in manual:
        if it.trip is None or it.trip < 0:
            it.trip = max(0, n_trips - 1)
        elif n_trips > 0:
            it.trip = min(it.trip, n_trips - 1)
    for it in undated:
        it.trip = 999


def build_trip_tree(items: list[InvoiceItem],
                    labels: dict[int, str] | None = None) -> list[tuple[str, list[InvoiceItem]]]:
    """返回 [(差旅标签, [items...]), ...]，段内排序：手动序(order)优先，其余按日期。
    labels：{段号: 自定义分组名}，用户重命名分组后覆盖自动标签。"""
    groups: dict[int, list[InvoiceItem]] = {}
    for it in items:
        groups.setdefault(it.trip, []).append(it)

    by_uid = {it.uid: it for it in items}

    def _time(it: InvoiceItem) -> str:
        # 发票没有自己的时间时，继承配对行程单的时间，让配套票据排在一起
        if it.time_str:
            return it.time_str
        mate = by_uid.get(it.paired_uid or "")
        return mate.time_str if mate else ""

    def sort_key(it: InvoiceItem):
        # 同日排序：①有发车/起飞/上车时间的按时间先后（多段火车/航班衔接正确）
        # ②无时间的（酒店、报销单等）排在同日有时间的票据之后
        # ③发票在前、行程单紧随其后（配套票据成组出现）
        stmt_rank = 1 if "行程单" in (it.content or "") else 0
        report_rank = 0 if (it.content or "") == "报销单" else 1   # 报销单永远排本段第一位
        t = _time(it)
        if it.order is not None:
            return (0, it.order, report_rank, stmt_rank, it.regroup_signals())
        has_t = 0 if t else 1
        return (1, report_rank, 0, it.regroup_signals()[0], has_t,
                t, stmt_rank, it.source_name)

    out = []
    for idx in sorted(groups):
        members = sorted(groups[idx], key=sort_key)
        if labels and idx in labels and labels[idx]:
            label = labels[idx]
        else:
            label = "未分组（日期未识别）" if idx == 999 else trip_label(idx + 1, members)
        out.append((label, members))
    return out
