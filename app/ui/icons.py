# -*- coding: utf-8 -*-
"""分类彩色图标：圆角方块 + 类别首字，纯 QPainter 绘制（无图片资源、无字体依赖）"""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap

# 分类 → (底色, 首字)
CATEGORY_STYLE = {
    "飞机":   ("#4c9aff", "飞"),
    "火车":   ("#499c54", "火"),
    "网约车": ("#d99c3c", "网"),
    "出租车": ("#e07040", "出"),
    "公交地铁": ("#35a3a3", "公"),
    "住宿":   ("#9d7bd8", "住"),
    "餐饮":   ("#d64f4f", "餐"),
    "过路费": ("#b08050", "过"),
    "其他":   ("#9aa0aa", "其"),
}
MANUAL_STYLE = ("#35b5a5", "手")       # 手工登记
GROUP_STYLE = ("#5c6bc0", "组")        # 差旅分组（文件夹形）

_cache: dict[tuple, QIcon] = {}


def _make(color: str, ch: str, size: int, folder: bool = False) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    m = size // 8
    if folder:                       # 差旅组：双色文件夹
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#7986cb"))
        p.drawRoundedRect(QRect(m, m + size // 6, size - 2 * m, size - 2 * m - size // 8), 3, 3)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRect(m, m + size // 4, size - 2 * m, size - 2 * m - size // 4), 3, 3)
        p.setPen(QColor("white"))
        f = QFont()
        f.setPixelSize(max(8, size - 10))
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRect(0, m + size // 4, size, size - 2 * m - size // 4),
                   Qt.AlignmentFlag.AlignCenter, ch)
    else:                            # 票据：圆角方块 + 首字
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRect(m, m, size - 2 * m, size - 2 * m), size // 4, size // 4)
        p.setPen(QColor("white"))
        f = QFont()
        f.setPixelSize(max(8, size - 8))
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRect(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, ch)
    p.end()
    return QIcon(pm)


def icon_for_category(category: str, size: int = 16) -> QIcon:
    key = (category, size, False)
    if key not in _cache:
        color, ch = CATEGORY_STYLE.get(category, CATEGORY_STYLE["其他"])
        _cache[key] = _make(color, ch, size)
    return _cache[key]


def icon_manual(size: int = 16) -> QIcon:
    key = ("__manual__", size, False)
    if key not in _cache:
        _cache[key] = _make(*MANUAL_STYLE, size)
    return _cache[key]


def icon_group(size: int = 16) -> QIcon:
    key = ("__group__", size, True)
    if key not in _cache:
        _cache[key] = _make(*GROUP_STYLE, size, folder=True)
    return _cache[key]


def app_logo(size: int = 48) -> QIcon:
    """应用 Logo：蓝底圆角 + 打印机白影（纯绘制，无资源文件）"""
    key = ("__logo__", size)
    if key in _cache:
        return _cache[key]
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 256.0
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#3574f0"))
    p.drawRoundedRect(QRect(8 * s, 8 * s, 240 * s, 240 * s), 48 * s, 48 * s)
    p.setBrush(QColor("#ffffff"))
    p.drawRoundedRect(QRect(48 * s, 96 * s, 160 * s, 88 * s), 12 * s, 12 * s)
    p.drawRect(QRect(88 * s, 60 * s, 80 * s, 44 * s))
    p.setBrush(QColor("#e8efff"))
    p.drawRoundedRect(QRect(68 * s, 128 * s, 120 * s, 84 * s), 8 * s, 8 * s)
    pen = p.pen()
    pen.setWidthF(8 * s)
    pen.setColor(QColor("#7ba3f5"))
    p.setPen(pen)
    for y in (152, 180):
        p.drawLine(int(88 * s), int(y * s), int(168 * s), int(y * s))
    p.end()
    _cache[key] = QIcon(pm)
    return _cache[key]
