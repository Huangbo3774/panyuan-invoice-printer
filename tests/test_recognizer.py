# -*- coding: utf-8 -*-
"""TC-1 识别器单元测试：中文大写金额、金额优先级、日期信号、销售方、路线、内容"""
from datetime import date

import pytest

from app.core import recognizer as R


class TestCNAmount:
    """TC-1.1 中文大写金额解析"""

    @pytest.mark.parametrize("text,expect", [
        ("捌拾捌圆肆角整", 88.40),
        ("贰拾叁圆整", 23.00),
        ("柒佰柒拾壹圆捌角壹分", 771.81),
        ("壹仟零玖拾玖圆玖角玖分", 1099.99),
        ("壹万贰仟叁佰肆拾伍圆陆角柒分", 12345.67),
        ("玖佰玖拾圆整", 990.00),
        ("壹佰零陆圆整", 106.00),
        ("叁圆零伍分", 3.05),
    ])
    def test_cn_amount(self, text, expect):
        assert R._cn_amount(text) == pytest.approx(expect, abs=0.005)

    def test_invalid(self):
        assert R._cn_amount("增值税电子普通发票") is None


class TestAmount:
    """TC-1.2 金额提取优先级"""

    def test_u汇率合计_大写优先于单_号税额(self):
        # 数电普票：唯一 ¥ 是税额(2.58)，总额只在大写
        t = "价税合计（大写）捌拾捌圆肆角整 金额 ¥\n2.58"
        assert R.parse_amount(t, "f.pdf", "网约车", "") == pytest.approx(88.40)

    def test_两个_号_求和(self):
        # 酒店票布局：¥728.12（金额）+ ¥43.69（税额），无大写小写合计
        t = "广东省税务局 ¥728.12\n¥43.69 柒佰"
        assert R.parse_amount(t, "h.pdf", "住宿", "") == pytest.approx(771.81)

    def test_多个_号_取末位(self):
        t = "¥1.00 ¥2.00 ¥3.00 ¥771.81"
        assert R.parse_amount(t, "h.pdf", "住宿", "") == pytest.approx(771.81)

    def test_航空行程单_CNY末位为合计(self):
        t = "票价 CNY 706.42 燃油附加费 CNY 155.96 增值税税额 CNY 77.62 民航发展基金 CNY 50.00 合计 CNY 990.00"
        assert R.parse_amount(t, "a.ofd", "飞机", "") == pytest.approx(990.00)

    def test_滴滴行程单_合计N元(self):
        t = "共2笔行程， 合计88.40元"
        assert R.parse_amount(t, "d.pdf", "网约车", "") == pytest.approx(88.40)

    def test_铁路票价(self):
        t = "二等座 票价：￥66.00 张三"
        assert R.parse_amount(t, "t.pdf", "火车", "") == pytest.approx(66.00)

    def test_文件名兜底_带元(self):
        assert R.parse_amount("无金额", "8月14日 32.3元.pdf", "网约车", "") == pytest.approx(32.3)

    def test_文件名兜底_下划线金额(self):
        assert R.parse_amount("", "260609_990.00_南航.ofd", "飞机", "") == pytest.approx(990.00)

    def test_无金额返回None(self):
        assert R.parse_amount("没有金额信息", "普通文件.pdf", "其他", "") is None


class TestDate:
    """TC-1.3 业务日期优先级（乘车/乘机/入离 > 文件名 > 开票）"""

    def test_火车乘车时间(self):
        t = "博罗站 广州东站 D7115 2026年06月12日 12:52开 二等座 开票日期:2026年10月23日"
        assert R.parse_date(t, "f.pdf", "火车") == (date(2026, 6, 12), "")

    def test_火车无时间取首个日期(self):
        t = "2026年06月11日 广州南 乘车日期 开票日期:2026年10月23日"
        assert R.parse_date(t, "f.pdf", "火车")[0] == date(2026, 6, 11)

    def test_行程起止日期(self):
        t = "行程起止日期：2026-08-13 至 2026-08-18 开票日期:2026-10-23"
        assert R.parse_date(t, "d.pdf", "网约车")[0] == date(2026, 8, 13)

    def test_飞机取首个日期为乘机日(self):
        t = "航班号 CZ3216 2026年06月08日 09:00 填开日期：2026年06月09日"
        assert R.parse_date(t, "a.ofd", "飞机")[0] == date(2026, 6, 8)

    def test_住宿入离日期区间(self):
        t = "入离日期:6-8至6-11,共3天,共1间 开票日期：2026年07月17日"
        d, dt = R.parse_date(t, "h.pdf", "住宿")
        assert d == date(2026, 6, 8)
        assert "6-8" in dt and "6-11" in dt

    def test_住宿文件名区间(self):
        d, dt = R.parse_date("开票日期：2026年06月12日", "6-12至6-18,共6天_1402.98_酒店.pdf", "住宿")
        assert d == date(2026, 6, 12) and dt

    def test_差旅时间_报销单(self):
        t = "报销单 差旅时间 2026-06-08 至 2026-06-18 申请日 2026-10-23"
        assert R.parse_date(t, "m.pdf", "其他")[0] == date(2026, 6, 8)

    def test_开票日期兜底(self):
        t = "电子发票 开票日期:2026年10月23日"
        assert R.parse_date(t, "x.pdf", "其他")[0] == date(2026, 10, 23)

    def test_文件名完整日期优先于开票(self):
        t = "开票日期:2026年10月23日"
        assert R.parse_date(t, "2026-06-11  23元高速票.pdf", "过路费")[0] == date(2026, 6, 11)

    def test_文件名yyMMdd(self):
        assert R.parse_date("无日期文本", "260609_990.00_南航.ofd", "其他")[0] == date(2026, 6, 9)

    def test_文件名月日_年份取开票年(self):
        t = "开票日期:2026年10月23日"
        assert R.parse_date(t, "6月8日与6月18日 106元 发票.pdf", "网约车")[0] == date(2026, 6, 8)

    def test_无日期返回None(self):
        assert R.parse_date("完全没有日期", "文件.pdf", "其他")[0] is None


class TestSeller:
    """TC-1.4 销售方（购买方在前销售方在后，取最后一个公司 token）"""

    def test_数电票取末位公司(self):
        t = "名称：某某科技有限公司 名称：北京滴滴出行科技有限公司"
        assert R.parse_seller(t) == "北京滴滴出行科技有限公司"

    def test_航空公司优先(self):
        t = "承运人 南航 CAN011 中国南方航空股份有限公司 某某科技有限公司"
        assert R.parse_seller(t, "飞机") == "中国南方航空股份有限公司"

    def test_深航_责任公司(self):
        t = "某某航空有限责任公司 某某科技有限公司"
        assert R.parse_seller(t, "飞机") == "某某航空有限责任公司"

    def test_酒店形态兜底(self):
        t = "某某酒店管理有限公司"
        assert R.parse_seller(t) == "某某酒店管理有限公司"

    def test_空文本(self):
        assert R.parse_seller("") == ""


class TestRoute:
    """TC-1.5 出发/到达地"""

    def test_航空(self):
        t = "自：XIY 西安 至：CAN 广州"
        assert R.parse_route(t, "飞机") == ("西安", "广州")

    def test_铁路站名加车次(self):
        t = "博罗站 广州东站 D7115 05车10F号"
        assert R.parse_route(t, "火车") == ("博罗站", "广州东站")

    def test_滴滴行程行(self):
        t = "1 快车 08-13 11:01 周四 咸阳市 白马河路|宜必思酒店 12.5"
        assert R.parse_route(t, "网约车") == ("白马河路", "宜必思酒店")

    def test_无路线(self):
        assert R.parse_route("啥都没有", "住宿") == ("", "")


class TestContent:
    """TC-1.6 票据内容"""

    @pytest.mark.parametrize("text,cat,seller,expect", [
        ("航空运输电子客票行程单", "飞机", "", "电子行程单"),
        ("电子发票（铁路电子客票）", "火车", "", "铁路电子客票"),
        ("滴滴出行-行程单", "网约车", "", "行程单"),
        ("旅客运输服务 滴滴", "网约车", "", "发票"),
        ("住宿服务 汉庭", "住宿", "某某酒店管理有限公司", "某某酒店管理有限公司"),
        ("通行费 高速", "过路费", "", "通行费发票"),
        ("某某科技报销单", "其他", "", "报销单"),
    ])
    def test_content(self, text, cat, seller, expect):
        assert R.parse_content(text, "f.pdf", cat, seller) == expect

    def test_高速行程单区分(self):
        assert R.parse_content("通行费 电子发票", "2026-06-11 23元高速票行程单.pdf", "过路费", "") == "通行费行程单"
