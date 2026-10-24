# -*- coding: utf-8 -*-
"""生成脱敏测试样例（无任何真实个人信息），供开发与 CI 使用：python make_fixtures.py
生成 tests/fixtures/in/ 下的合成发票 PDF/OFD 替代真实 testdata。"""
import os
import sys

import fitz

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests", "fixtures", "in")
BUYER = "某某科技有限公司"
SELLER_TAXI = "某某出行科技有限公司"
SELLER_AIR = "某某航空股份有限公司"
SELLER_HOTEL = "某某酒店管理有限公司"


def _pdf(name, lines, landscape=False, sz=11):
    doc = fitz.open()
    w, h = (595, 397) if landscape else (595, 842)
    page = doc.new_page(width=w, height=h)
    y = 30
    for ln in lines:
        page.insert_textbox(fitz.Rect(20, y, w - 20, y + sz * 2.2), ln,
                            fontname="china-s", fontsize=sz)
        y += sz * 2.2
    doc.save(os.path.join(OUT, name))
    doc.close()


def main():
    os.makedirs(OUT, exist_ok=True)
    # 飞机行程单（OFD 太复杂，样例用 PDF 模拟同等文本信号）
    _pdf("260608_990.00_某某航空股份有限公司.pdf", [
        "航空运输电子客票行程单", "旅客姓名：张三", "承运人：某某航空  航班号：CZ0000",
        "日期：2026年06月08日  09:00", "自：XIY 西安  至：CAN 广州",
        "票价 CNY 706.42  燃油附加费 CNY 155.96  合计 CNY 990.00",
        "填开日期：2026年06月09日", f"填开单位：{SELLER_AIR}",
    ], landscape=True)
    # 火车票
    _pdf("261023_66.00_铁路电子客票.pdf", [
        "电子发票（铁路电子客票）", "博罗站 广州东站 D7115",
        "2026年06月12日 12:52开  二等座", "票价：￥66.00",
        "开票日期:2026年10月23日", f"购买方名称:{BUYER}",
    ])
    # 滴滴发票+行程单对
    _pdf("260813_88.40_某某出行科技有限公司.pdf", [
        "电子发票（普通发票）  旅客运输服务", "滴滴出行",
        f"名称：{BUYER}", f"名称：{SELLER_TAXI}",
        "价税合计（大写）捌拾捌圆肆角整", "开票日期: 2026年10月23日",
    ])
    _pdf("260813_88.40_行程单.pdf", [
        "滴滴出行-行程单", "行程起止日期：2026-08-13 至 2026-08-18",
        "共2笔行程， 合计88.40元",
    ])
    # 酒店周结（带入离日期桥接信号）
    _pdf("260608_771.81_某某酒店管理有限公司.pdf", [
        "电子发票（增值税专用发票）", f"名称：{SELLER_HOTEL}",
        "入离日期:6-8至6-11,共3天,共1间",
        "价税合计（大写）柒佰柒拾壹圆捌角壹分 （小写）¥771.81",
        "开票日期：2026年07月17日",
    ])
    # 高速票
    _pdf("2026-06-11_23元高速票.pdf", [
        "电子发票（普通发票）  通行费", "开票日期:2026年06月11日",
        "价税合计（大写）贰拾叁圆整",
    ])
    # 报销单（应默认不打印）
    _pdf("MCBX-202610-0001（测试-差旅）.pdf", [
        "某某科技报销单", "报销单号 MCBX-202610-0001",
        "差旅时间 2026-06-08 至 2026-06-18", "报销总额 5,389.79",
    ])
    # 拍照发票（图片，走 OCR 链路）
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 600, 450))
    pix.clear_with(245)
    pix.save(os.path.join(OUT, "拍照发票_出租车20元.png"))
    print("样例生成完毕：", OUT)
    for f in sorted(os.listdir(OUT)):
        print(" -", f)


if __name__ == "__main__":
    sys.exit(main())
