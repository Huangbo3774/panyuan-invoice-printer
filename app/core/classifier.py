# -*- coding: utf-8 -*-
"""票种分类：关键词规则（文本 + 文件名联合匹配，先命中先赢）"""
from __future__ import annotations

import re

from ..config import (CAT_FLIGHT, CAT_HOTEL, CAT_HSR, CAT_MEAL, CAT_OTHER,
                      CAT_RIDE, CAT_TAXI, CAT_TOLL, CAT_TRAIN, CAT_TRANSIT)

# 有序规则：交通类 > 过路费 > 住宿餐饮（报销单在 classify 里先精确判定）
RULES: list[tuple[str, list[str]]] = [
    (CAT_FLIGHT,  ["电子客票行程单", "航空运输", "航空电子客票", "航班号", "登机牌",
                   "民航发展基金", "机票", "ETICKET", "ETKT"]),
    (CAT_TRAIN,   ["铁路电子客票", "铁路客票", "铁路旅客", "12306", "乘车日期",
                   "火车票", "二等座", "一等座", "商务座", "客票级别"]),
    (CAT_TOLL,    ["通行费", "高速公路", "过路费", "路桥费", "高速票"]),
    (CAT_RIDE,    ["滴滴", "网约车", "网络预约出租", "行程单", "T3出行", "曹操出行",
                   "高德打车", "花小猪", "旅途客运"]),
    (CAT_TAXI,    ["出租车发票", "出租汽车", "客运出租"]),
    (CAT_TRANSIT, ["地铁", "城市轨道交通", "公交", "一卡通", "乘车码"]),
    (CAT_HOTEL,   ["住宿服务", "住宿费", "酒店", "宾馆", "旅馆", "客栈", "民宿", "客房"]),
    (CAT_MEAL,    ["餐饮", "餐费", "饭店", "酒楼", "餐厅", "饮食"]),
]

# 报销单（审批附件）的精确标记：必须命中"报销单号/出差报销单/费用报销单/MCBX-"等，
# 不能只凭文件名里"报销单"三个字就误判——滴滴行程单的官方文件名就叫
# 「滴滴出行行程报销单」，它其实是网约车行程单，必须参与打印与台账
_REIMBURSE_RE = re.compile(r"报销单号|出差报销单|费用报销单|报销申请单|付款申请|MCBX-")
# 明确是行程单/网约车票据的，永远不算报销单


def _is_reimbursement_form(text: str, filename: str) -> bool:
    blob = (text + "\n" + filename).replace("\u3000", " ")
    # 仅当"文件名或文本开头"就表明是网约车行程单时才排除；
    # 不能因报销单明细表里出现"打车-网约车"字样就放过
    if "行程单" in filename or "滴滴" in filename:
        return False
    if any(m in blob[:120] for m in ("滴滴出行", "DIDI TRAVEL", "行程单")):
        return False
    return bool(_REIMBURSE_RE.search(blob))


def classify(text: str, filename: str) -> tuple[str, bool]:
    """返回 (分类, 是否默认参与打印)"""
    blob = (text + "\n" + filename).replace("\u3000", " ")
    if _is_reimbursement_form(text, filename):
        # 报销单是系统里填报生成的汇总单，本身就是要打印的（排在每段第一位）
        return CAT_OTHER, True
    for cat, keywords in RULES:
        for kw in keywords:
            if kw in blob:
                if cat == CAT_TRAIN and re.search(r"(?:^|[^A-Za-z0-9])([GDC]\d{1,4})(?=[^0-9]|$)", blob):
                    return CAT_HSR, True    # G/D/C 车次 = 高铁/动车
                return cat, True
    return CAT_OTHER, True


def guess_form(kind: str) -> str:
    """发票形式：拍照图片默认纸质，其余电子"""
    return "纸质发票" if kind == "image" else "电子发票"
