# -*- coding: utf-8 -*-
"""v2.0.0 主题：墨蓝深色 + 冷调层次 + 线性图标。

设计要点（参考磐远 UI 规范与本地软件质感指南，落到 Qt）：
- 全窗口透明底 + 主窗口/对话框渐变底，卡片/输入框/表格各有明度层级，不再一片死黑；
- 统一 8px 圆角、34px 控件高度、8px 间距网格，所有控件四态（hover/press/focus/disabled）；
- 颜色只从这里取，页面代码不再散落色值；下拉/勾选/滚动条全部重绘；
- 图标统一 Kubai 线性 24 网格（assets/icons）。
"""
from __future__ import annotations

import os
import sys

# ---- 颜色 token ----
BG_TOP = "#11151e"        # 窗口渐变顶
BG_BOTTOM = "#090b10"     # 窗口渐变底
BG_PANEL = "#0e1118"      # 工具栏/状态栏
BG_CARD = "#121722"       # 一级卡片（元数据卡/表格）
BG_CARD_2 = "#171d29"     # 二级面（浮层/菜单）
BG_RAISED = "#1e2533"     # hover
BG_INPUT = "#0d1118"      # 输入框
BORDER = "rgba(255,255,255,0.075)"
BORDER_STRONG = "rgba(255,255,255,0.14)"
TEXT = "#e9edf5"
TEXT_DIM = "#96a1b4"
TEXT_FAINT = "#677287"
ACCENT = "#5b7cf5"
ACCENT_HOVER = "#6f8dff"
ACCENT_PRESS = "#4c6de6"
ACCENT_SOFT = "rgba(91,124,245,0.16)"
SELECTION = "rgba(91,124,245,0.20)"
SUCCESS = "#4cc38a"
WARNING = "#e0a84c"
DANGER = "#e56060"
GOLD = "#d9b98a"          # 少量暖金点缀（分区标题/分隔）


def _icon_url(name: str) -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    bases = [here, os.path.dirname(os.path.dirname(here))]
    if getattr(sys, "frozen", False):
        bases.append(os.path.dirname(sys.executable))
    for b in bases:
        p = os.path.join(b, "assets", "icons", name)
        if os.path.isfile(p):
            return os.path.abspath(p).replace("\\", "/")
    return ""


_CHEV_DOWN = _icon_url("chevron-down-muted.svg")
_CHEV_UP = _icon_url("chevron-up-muted.svg")
_CHEV_RIGHT = _icon_url("chevron-right-muted.svg")
_CHECK_WHITE = _icon_url("check-white.svg")

QSS = f"""
* {{ outline: none; }}
QWidget {{
    background: transparent;
    color: {TEXT};
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
    font-size: 13px;
}}
QMainWindow, QDialog {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 {BG_TOP}, stop:1 {BG_BOTTOM});
}}
QMainWindow::separator {{ background: {BORDER}; width: 1px; }}

/* ---------- 工具栏 ---------- */
QToolBar {{
    background: rgba(14,17,24,0.94);
    border: none;
    border-bottom: 1px solid rgba(255,255,255,0.06);
    padding: 8px 12px;
    spacing: 2px;
}}
QToolBar QToolButton {{
    background: transparent;
    color: #c8d1e0;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 6px 9px;
}}
QToolBar QToolButton:hover {{
    background: rgba(255,255,255,0.055);
    border-color: rgba(255,255,255,0.06);
    color: #f3f6fb;
}}
QToolBar QToolButton:pressed {{
    background: {ACCENT_SOFT};
    color: #ffffff;
}}
QToolBar QToolButton:disabled {{ color: {TEXT_FAINT}; }}
QToolBar QToolButton::menu-button {{
    border: none;
    width: 15px;
}}
QToolBar QToolButton::menu-arrow {{
    image: url("{_CHEV_DOWN}");
    width: 10px; height: 10px;
}}
QToolBar::separator {{
    background: rgba(255,255,255,0.07);
    width: 1px;
    margin: 8px 5px;
}}

/* ---------- 按钮 ---------- */
QPushButton {{
    background: rgba(255,255,255,0.045);
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 14px;
    color: #dbe2ee;
    min-height: 22px;
}}
QPushButton:hover {{
    background: rgba(255,255,255,0.075);
    border-color: {BORDER_STRONG};
    color: #ffffff;
}}
QPushButton:pressed {{ background: {ACCENT_SOFT}; }}
QPushButton:disabled {{
    color: #5b6578;
    background: rgba(255,255,255,0.025);
    border-color: rgba(255,255,255,0.04);
}}
QPushButton[class="primary"] {{
    background: {ACCENT};
    border: 1px solid rgba(255,255,255,0.16);
    color: #ffffff;
    font-weight: 600;
    padding: 7px 18px;
}}
QPushButton[class="primary"]:hover {{ background: {ACCENT_HOVER}; }}
QPushButton[class="primary"]:pressed {{ background: {ACCENT_PRESS}; }}
QPushButton[class="primary"]:disabled {{ background: #2c3a5c; color: #8294b8; }}
QPushButton[class="danger"] {{ background: transparent; border-color: rgba(229,96,96,0.55); color: {DANGER}; }}
QPushButton[class="danger"]:hover {{ background: rgba(229,96,96,0.13); }}
QPushButton[class="icon"] {{
    padding: 0;
    min-width: 32px; max-width: 32px;
    min-height: 32px; max-height: 32px;
    border-radius: 8px;
}}

/* ---------- 输入控件 ---------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {{
    background: {BG_INPUT};
    border: 1px solid rgba(255,255,255,0.09);
    border-radius: 8px;
    padding: 5px 10px;
    color: #eef2f9;
    selection-background-color: rgba(91,124,245,0.45);
    selection-color: #ffffff;
    min-height: 24px;
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover,
QDoubleSpinBox:hover, QDateEdit:hover {{
    border-color: rgba(255,255,255,0.16);
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus,
QDoubleSpinBox:focus, QDateEdit:focus {{
    border-color: rgba(111,141,255,0.9);
    background: #0f1520;
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled,
QDoubleSpinBox:disabled, QDateEdit:disabled {{
    color: {TEXT_FAINT};
    background: rgba(255,255,255,0.025);
}}
QComboBox {{ padding-right: 28px; }}
QDateEdit {{ padding-right: 24px; }}
QComboBox::drop-down, QDateEdit::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 26px;
    border: none;
    background: transparent;
}}
QComboBox::down-arrow, QDateEdit::down-arrow {{
    image: url("{_CHEV_DOWN}");
    width: 13px; height: 13px;
}}
QComboBox QAbstractItemView {{
    background: {BG_CARD_2};
    border: 1px solid rgba(255,255,255,0.10);
    border-radius: 8px;
    padding: 4px;
    selection-background-color: {ACCENT_SOFT};
    selection-color: #ffffff;
}}
QComboBox QAbstractItemView::item {{ padding: 6px 8px; min-height: 24px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QDateEdit::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 20px; border: none; background: transparent;
    margin: 3px 4px 0 0;
}}
/* 日期/金额内部文本框不再叠加外层内边距，否则日期会被右侧箭头遮住最后一位 */
QDateEdit QLineEdit, QSpinBox QLineEdit, QDoubleSpinBox QLineEdit {{
    padding: 0;
    min-height: 0;
    border: none;
    background: transparent;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button, QDateEdit::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 20px; border: none; background: transparent;
    margin: 0 4px 3px 0;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QDateEdit::up-arrow {{
    image: url("{_CHEV_UP}"); width: 9px; height: 9px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QDateEdit::down-arrow {{
    image: url("{_CHEV_DOWN}"); width: 9px; height: 9px;
}}
QCalendarWidget QWidget {{ background: {BG_CARD_2}; color: {TEXT}; }}
QCalendarWidget QAbstractItemView {{
    background: {BG_CARD}; color: {TEXT};
    selection-background-color: {ACCENT}; selection-color: white;
}}
QCalendarWidget QToolButton {{ color: {TEXT}; background: transparent; }}
QCalendarWidget QToolButton:hover {{ background: {ACCENT_SOFT}; }}

/* ---------- 树 / 表格 ---------- */
QTreeWidget, QTableWidget, QTreeView, QTableView {{
    background: {BG_CARD};
    border: 1px solid rgba(255,255,255,0.06);
    border-radius: 12px;
    alternate-background-color: rgba(255,255,255,0.018);
    padding: 2px;
    selection-background-color: transparent;
    show-decoration-selected: 0;
}}
QTreeWidget::item, QTableWidget::item {{
    padding: 6px 4px;
}}
QTreeWidget::item:hover, QTableWidget::item:hover {{
    background: rgba(255,255,255,0.04);
}}
QTreeWidget::item:selected, QTableWidget::item:selected {{
    background: {SELECTION};
    color: #f5f8ff;
}}
QTreeWidget::branch, QTreeView::branch {{
    background: transparent;
    border-image: none;
    image: none;
}}
QTreeWidget::branch:has-children:!has-siblings:closed,
QTreeWidget::branch:closed:has-children:has-siblings,
QTreeView::branch:has-children:!has-siblings:closed,
QTreeView::branch:closed:has-children:has-siblings {{
    image: url("{_CHEV_RIGHT}");
    width: 14px; height: 14px;
}}
QTreeWidget::branch:open:has-children:!has-siblings,
QTreeWidget::branch:open:has-children:has-siblings,
QTreeView::branch:open:has-children:!has-siblings,
QTreeView::branch:open:has-children:has-siblings {{
    image: url("{_CHEV_DOWN}");
    width: 14px; height: 14px;
}}
QTreeWidget::branch:selected, QTreeView::branch:selected {{ background: transparent; }}
QTreeWidget::branch:hover, QTreeView::branch:hover {{ background: transparent; }}
QHeaderView::section {{
    background: rgba(255,255,255,0.012);
    color: #7f8ba1;
    border: none;
    border-bottom: 1px solid rgba(255,255,255,0.07);
    padding: 9px 8px;
    font-size: 12px;
    font-weight: 600;
}}
QTableCornerButton::section {{ background: transparent; border: none; }}

/* ---------- 滚动条 ---------- */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 3px 2px; }}
QScrollBar::handle:vertical {{
    background: rgba(255,255,255,0.14);
    border-radius: 4px;
    min-height: 36px;
}}
QScrollBar::handle:vertical:hover {{ background: rgba(255,255,255,0.24); }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px 3px; }}
QScrollBar::handle:horizontal {{
    background: rgba(255,255,255,0.14);
    border-radius: 4px;
    min-width: 36px;
}}
QScrollBar::handle:horizontal:hover {{ background: rgba(255,255,255,0.24); }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---------- 分割器 / 菜单 ---------- */
QSplitter::handle {{ background: rgba(255,255,255,0.045); }}
QSplitter::handle:hover {{ background: rgba(111,141,255,0.55); }}
QGroupBox {{
    border: 1px solid {BORDER};
    border-radius: 10px;
    margin-top: 10px;
    padding: 10px;
    background: {BG_CARD};
    font-weight: 600;
    color: #dbe2ee;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px; top: 0px;
    padding: 0 6px;
    color: {TEXT_DIM};
    background: {BG_CARD};
}}
QMenu {{
    background: {BG_CARD_2};
    border: 1px solid rgba(255,255,255,0.10);
    border-radius: 10px;
    padding: 6px;
}}
QMenu::item {{
    padding: 8px 26px 8px 10px;
    border-radius: 6px;
    color: #d8e0ed;
}}
QMenu::item:selected {{ background: {ACCENT_SOFT}; color: #ffffff; }}
QMenu::item:disabled {{ color: {TEXT_FAINT}; }}
QMenu::separator {{ height: 1px; background: rgba(255,255,255,0.07); margin: 5px 8px; }}
QMenu::icon {{ margin-left: 4px; }}

/* ---------- 状态栏 / 进度条 ---------- */
QStatusBar {{
    background: rgba(10,13,19,0.9);
    border-top: 1px solid rgba(255,255,255,0.055);
    color: {TEXT_DIM};
    min-height: 30px;
}}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {TEXT_DIM}; font-size: 12px; }}
QStatusBar QLabel[class="total"] {{ color: #e9edf5; font-weight: 600; }}
QProgressBar {{
    background: rgba(255,255,255,0.07);
    border: none;
    border-radius: 3px;
    min-height: 6px; max-height: 6px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 {ACCENT}, stop:1 #86a3ff);
    border-radius: 3px;
}}

/* ---------- 复选框（圆角 + 白色对勾） ---------- */
QCheckBox {{ spacing: 8px; background: transparent; color: #dbe2ee; }}
QCheckBox::indicator {{
    width: 18px; height: 18px;
    border: 1px solid rgba(255,255,255,0.18);
    border-radius: 5px;
    background: {BG_INPUT};
}}
QCheckBox::indicator:hover {{
    border-color: rgba(111,141,255,0.75);
    background: #111a2b;
}}
QCheckBox::indicator:checked {{
    background: rgba(91,124,245,0.22);
    border-color: rgba(111,141,255,0.75);
    image: url("{_CHECK_WHITE}");
}}
QCheckBox::indicator:checked:hover {{
    background: rgba(91,124,245,0.32);
    border-color: #93adff;
}}
QCheckBox::indicator:disabled {{
    background: rgba(255,255,255,0.04);
    border-color: rgba(255,255,255,0.08);
}}
/* 树表里的勾选列（打印列）与普通复选框同一套样式 */
QTreeView::indicator, QTreeWidget::indicator {{
    width: 18px; height: 18px;
    border: 1px solid rgba(255,255,255,0.18);
    border-radius: 5px;
    background: {BG_INPUT};
}}
QTreeView::indicator:hover, QTreeWidget::indicator:hover {{
    border-color: rgba(111,141,255,0.75);
    background: #111a2b;
}}
QTreeView::indicator:checked, QTreeWidget::indicator:checked {{
    background: rgba(91,124,245,0.22);
    border-color: rgba(111,141,255,0.75);
    image: url("{_CHECK_WHITE}");
}}
QTreeView::indicator:checked:hover, QTreeWidget::indicator:checked:hover {{
    background: rgba(91,124,245,0.32);
    border-color: #93adff;
}}

/* ---------- 提示 / 文本层级 ---------- */
QToolTip {{
    background: #1a2130;
    color: #e9edf5;
    border: 1px solid rgba(255,255,255,0.12);
    padding: 6px 9px;
    border-radius: 6px;
}}
QLabel {{ background: transparent; color: {TEXT}; }}
QLabel[class="dim"] {{ color: {TEXT_DIM}; }}
QLabel[class="faint"] {{ color: {TEXT_FAINT}; }}
QLabel[class="accent"] {{ color: #86a3ff; }}
QLabel[class="gold"] {{ color: {GOLD}; }}
QLabel[class="warn"] {{ color: {WARNING}; }}
QLabel[class="title"] {{ font-size: 16px; font-weight: 600; color: #f2f5fb; }}
QLabel[class="field"] {{ color: #7f8ba1; font-size: 12px; }}
QLabel[class="chip"] {{
    background: rgba(255,255,255,0.045);
    border: 1px solid rgba(255,255,255,0.06);
    border-radius: 6px;
    padding: 4px 10px;
    color: {TEXT_DIM};
    font-size: 12px;
}}

/* ---------- 组件容器 ---------- */
QFrame#metaBar {{
    background: {BG_CARD};
    border: 1px solid rgba(255,255,255,0.065);
    border-radius: 12px;
}}
QFrame#segmented {{
    background: {BG_INPUT};
    border: 1px solid rgba(255,255,255,0.08);
    border-radius: 8px;
}}
QFrame#segmented QPushButton {{
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 5px 12px;
    color: {TEXT_DIM};
    font-size: 12px;
    min-height: 18px;
}}
QFrame#segmented QPushButton:hover {{ color: #e9edf5; background: rgba(255,255,255,0.04); }}
QFrame#segmented QPushButton:checked {{
    background: {ACCENT_SOFT};
    color: #dfe8ff;
}}
QToolButton[class="subtle"] {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px 8px;
    color: {TEXT_DIM};
    font-size: 12px;
}}
QToolButton[class="subtle"]:hover {{
    background: rgba(255,255,255,0.05);
    color: #e9edf5;
}}
QScrollArea#previewScroll {{
    background: #0c1017;
    border: 1px solid rgba(255,255,255,0.055);
    border-radius: 12px;
}}
QScrollArea#previewScroll QWidget#qt_scrollarea_viewport {{ background: #0c1017; }}
QLabel#preview {{ background: transparent; color: {TEXT_DIM}; }}
"""


def apply_theme(app) -> None:
    from PySide6.QtGui import QColor, QPalette
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(BG_TOP))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Base, QColor(BG_INPUT))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(BG_CARD))
    pal.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Button, QColor(BG_CARD))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#2a3a63"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#f5f8ff"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1a2130"))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(TEXT_FAINT))
    app.setPalette(pal)
    app.setStyleSheet(QSS)
