# -*- coding: utf-8 -*-
"""图标体系（v2.0.0）：
- 按钮/动作：Kubai 线性 SVG（24 网格，assets/icons），按主题色实时着色
- 票据类型：系统彩色 emoji（Segoe UI Emoji，Win10/11 自带，零资源依赖）
"""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QByteArray, QRect, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap

try:                                  # 确保 PyInstaller 打包 QtSvg 插件
    from PySide6.QtSvg import QSvgRenderer  # noqa: F401
    _HAS_SVG = True
except Exception:                     # pragma: no cover
    _HAS_SVG = False

# 票据类型 → 彩色 emoji
CATEGORY_EMOJI = {
    "飞机": "✈️",
    "火车": "🚂",
    "高铁": "🚄",
    "网约车": "🚗",
    "出租车": "🚕",
    "公交地铁": "🚇",
    "住宿": "🏨",
    "餐饮": "🍽️",
    "过路费": "🛣️",
    "其他": "📄",
}
EMOJI_MANUAL = "📝"
EMOJI_REPORT = "📋"      # 汇总报销单
EMOJI_GROUP = "🧳"       # 差旅分组（行李箱）

_TEXT_COLOR = "#c8d1e0"  # 工具栏图标默认色（与主题次级文字一致）
_emoji_cache: dict[tuple, QIcon] = {}
_svg_cache: dict[tuple, QIcon] = {}


# ---------------------------------------------------------------- 基础目录
def _assets_dir() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    bases = [here, os.path.dirname(os.path.dirname(here))]
    if getattr(sys, "frozen", False):
        bases.append(os.path.dirname(sys.executable))
    for b in bases:
        d = os.path.join(b, "assets")
        if os.path.isdir(d):
            return d
    return ""


def _emoji_pixmap(ch: str, size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    f = QFont("Segoe UI Emoji")
    f.setPixelSize(int(size * 0.82))
    p.setFont(f)
    p.drawText(QRect(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, ch)
    p.end()
    return pm


def emoji_icon(ch: str, size: int = 16) -> QIcon:
    """彩色 emoji 图标（系统 emoji 字体渲染）"""
    key = (ch, size)
    if key not in _emoji_cache:
        icon = QIcon()
        for sz in (size, size * 2):
            icon.addPixmap(_emoji_pixmap(ch, sz))
        _emoji_cache[key] = icon
    return _emoji_cache[key]


def icon_for_category(category: str, size: int = 16) -> QIcon:
    return emoji_icon(CATEGORY_EMOJI.get(category, CATEGORY_EMOJI["其他"]), size)


def icon_for_item(item, size: int = 16) -> QIcon:
    """按票据内容细化：报销单📋 / 手工登记📝 / 分类 emoji"""
    content = getattr(item, "content", "") or ""
    if content == "报销单":
        return emoji_icon(EMOJI_REPORT, size)
    if getattr(item, "kind", "") == "manual":
        return emoji_icon(EMOJI_MANUAL, size)
    return icon_for_category(getattr(item, "category", "其他"), size)


def icon_group(size: int = 16) -> QIcon:
    return emoji_icon(EMOJI_GROUP, size)


# ---------------------------------------------------------------- SVG 动作图标
def svg_icon(name: str, color: str = _TEXT_COLOR, size: int = 18) -> QIcon:
    """加载 assets/icons/<name>.svg，按 color 着色（currentColor 替换）"""
    key = (name, color, size)
    if key in _svg_cache:
        return _svg_cache[key]
    adir = _assets_dir()
    path = os.path.join(adir, "icons", f"{name}.svg") if adir else ""
    if not (path and os.path.isfile(path) and _HAS_SVG):
        return QIcon()
    try:
        svg = open(path, "r", encoding="utf-8").read()
        # iconify 版 lucide 部分子元素带 fill="currentColor" 会把线框图标填成实心——
        # lucide 是纯描边体系，统一清掉 fill，只保留 stroke 着色
        svg = svg.replace('fill="currentColor"', 'fill="none"').replace("currentColor", color)
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        icon = QIcon()
        for sz in (size, size * 2, size * 3):
            pm = QPixmap(sz, sz)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            renderer.render(p)
            p.end()
            icon.addPixmap(pm)
        _svg_cache[key] = icon
        return icon
    except Exception:
        return QIcon()


def app_logo(size: int = 48) -> QIcon:
    """应用 Logo：优先 assets/icon_128.png，回退程序绘制"""
    adir = _assets_dir()
    p = os.path.join(adir, "icon_128.png") if adir else ""
    if p and os.path.isfile(p):
        return QIcon(p)
    return svg_icon("printer", "#ffffff", 48)
