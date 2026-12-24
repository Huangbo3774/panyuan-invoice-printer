# -*- coding: utf-8 -*-
"""网约车票据配对：发票 ↔ 行程单按金额一一对应，并统一采用行程真实时间。

规则：
- 只在「网约车 / 出租车」内配对，发票与行程单按金额（精确到分）一对一匹配；
  金额多对多时按日期就近；
- 配对后发票的日期改为行程单的真实行程开始日（报销按真实发生时间），
  双方 date_text 带上行程起止区间，paired_uid 互相指向；
- 配对失败（无行程单）不影响发票本身，仅记录未配对。
"""
from __future__ import annotations

from datetime import date

from ..models import InvoiceItem

RIDE_CATS = {"网约车", "出租车"}


def _is_statement(it: InvoiceItem) -> bool:
    return "行程单" in (it.content or "")


def pair_network_ride(items: list[InvoiceItem]) -> dict:
    """就地配对，返回统计 {paired, invoices, statements}"""
    rides = [it for it in items if it.category in RIDE_CATS]
    invs = [it for it in rides if not _is_statement(it)]
    stmts = [it for it in rides if _is_statement(it)]
    used: set[str] = set()
    paired = 0

    def _key(d):
        return d or date(1900, 1, 1)

    for inv in invs:
        if inv.amount is None:
            continue
        cands = [s for s in stmts
                 if s.uid not in used and s.amount is not None
                 and abs(s.amount - inv.amount) < 0.005]
        if not cands:
            continue
        # 金额相同优先，日期就近（行程单行程日 vs 发票开票日）
        cands.sort(key=lambda s: abs(_key(s.date) - _key(inv.date)).days)
        st = cands[0]
        used.add(st.uid)
        inv.paired_uid, st.paired_uid = st.uid, inv.uid
        # 统一采用行程真实时间
        real = st.date or inv.date
        if st.date is None and inv.date is not None:
            st.date = inv.date
        if real is not None:
            inv.date = real
        if st.date_text:
            inv.date_text = st.date_text
        paired += 1

    return {"paired": paired, "invoices": len(invs), "statements": len(stmts)}
