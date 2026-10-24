# -*- coding: utf-8 -*-
"""票种分类：关键词规则（文本 + 文件名联合匹配，先命中先赢）"""
from __future__ import annotations

import re

from ..config import (CAT_FLIGHT, CAT_HOTEL, CAT_MEAL, CAT_OTHER, CAT_RIDE,
                      CAT_TAXI, CAT_TOLL, CAT_TRAIN, CAT_TRANSIT)

# 有序规则：报销单 > 交通类 > 过路费 > 住宿餐饮 > 其他
RULES: list[tuple[str, list[str]]] = [
    (CAT_OTHER,   ["报销单", "MCBX-", "付款申请", "费用报销"]),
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

# 归类到"其他"且默认不参与一键打印的关键词（报销单等非票据附件）
NON_INVOICE_MARKS = ("报销单", "MCBX-", "付款申请", "费用报销")


def classify(text: str, filename: str) -> tuple[str, bool]:
    """返回 (分类, 是否默认参与打印)"""
    blob = (text + "\n" + filename).replace("\u3000", " ")
    for cat, keywords in RULES:
        for kw in keywords:
            if kw in blob:
                include = not any(m in blob for m in NON_INVOICE_MARKS)
                return cat, include
    return CAT_OTHER, True


def guess_form(kind: str) -> str:
    """发票形式：拍照图片默认纸质，其余电子"""
    return "纸质发票" if kind == "image" else "电子发票"
