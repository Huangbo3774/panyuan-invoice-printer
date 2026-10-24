# -*- coding: utf-8 -*-
"""ZCode 风格深色主题：扁平、低对比层次、蓝色强调色、统一圆角与间距"""

BG_BASE = "#1b1d21"      # 窗口底
BG_PANEL = "#22252a"     # 面板/工具栏
BG_RAISED = "#2a2e34"    # 悬浮/hover
BG_INPUT = "#1d2025"     # 输入框
BORDER = "#363b42"
TEXT = "#d7dae0"
TEXT_DIM = "#9aa0aa"
ACCENT = "#3574f0"
ACCENT_HOVER = "#4c84f6"
SELECTION = "#2a4d86"
SUCCESS = "#499c54"
WARNING = "#d99c3c"
DANGER = "#d64f4f"

QSS = f"""
* {{ outline: none; }}
QWidget {{
    background: {BG_BASE};
    color: {TEXT};
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}}
QMainWindow::separator {{ background: {BORDER}; width: 1px; }}

/* ---------- 工具栏 ---------- */
QToolBar {{
    background: {BG_PANEL};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 4px 8px;
    spacing: 4px;
}}
QToolBar QToolButton {{
    background: transparent;
    color: {TEXT};
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 10px;
}}
QToolBar QToolButton:hover {{ background: {BG_RAISED}; border-color: {BORDER}; }}
QToolBar QToolButton:pressed {{ background: {SELECTION}; }}
QToolBar::separator {{ background: {BORDER}; width: 1px; margin: 6px 4px; }}

/* ---------- 按钮 ---------- */
QPushButton {{
    background: {BG_RAISED};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 5px 14px;
    color: {TEXT};
}}
QPushButton:hover {{ border-color: #4a5058; background: #31353c; }}
QPushButton:pressed {{ background: {SELECTION}; }}
QPushButton:disabled {{ color: {TEXT_DIM}; background: {BG_PANEL}; }}
QPushButton[class="primary"] {{
    background: {ACCENT};
    border: none;
    color: white;
    font-weight: 500;
}}
QPushButton[class="primary"]:hover {{ background: {ACCENT_HOVER}; }}
QPushButton[class="primary"]:disabled {{ background: #2c3d5e; color: #8fa4c7; }}
QPushButton[class="danger"] {{ background: transparent; border-color: {DANGER}; color: {DANGER}; }}
QPushButton[class="danger"]:hover {{ background: rgba(214,79,79,0.15); }}

/* ---------- 输入控件 ---------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {{
    background: {BG_INPUT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 4px 8px;
    selection-background-color: {ACCENT};
    min-height: 22px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus {{
    border-color: {ACCENT};
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{
    image: none; border-left: 4px solid transparent; border-right: 4px solid transparent;
    border-top: 5px solid {TEXT_DIM}; margin-right: 6px;
}}
QComboBox QAbstractItemView {{
    background: {BG_PANEL};
    border: 1px solid {BORDER};
    selection-background-color: {SELECTION};
    selection-color: {TEXT};
}}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 16px; }}

/* ---------- 树 / 表格 ---------- */
QTreeWidget, QTableWidget, QTreeView, QTableView {{
    background: {BG_BASE};
    border: 1px solid {BORDER};
    border-radius: 6px;
    alternate-background-color: #1f2126;
}}
QTreeWidget::item, QTableWidget::item {{ padding: 4px 2px; }}
QTreeWidget::item:selected, QTableWidget::item:selected {{ background: {SELECTION}; }}
QTreeWidget::item:hover, QTableWidget::item:hover {{ background: {BG_RAISED}; }}
QHeaderView::section {{
    background: {BG_PANEL};
    color: {TEXT_DIM};
    border: none;
    border-bottom: 1px solid {BORDER};
    border-right: 1px solid #2c3037;
    padding: 6px 8px;
    font-weight: 500;
}}
QTableCornerButton::section {{ background: {BG_PANEL}; border: none; }}

/* ---------- 滚动条 ---------- */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #3c424b; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #4a515c; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #3c424b; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---------- 分割器 / 标签组 / 菜单 ---------- */
QSplitter::handle {{ background: {BORDER}; }}
QSplitter::handle:hover {{ background: {ACCENT}; }}
QGroupBox {{
    border: 1px solid {BORDER};
    border-radius: 6px;
    margin-top: 10px;
    padding: 8px;
    background: {BG_PANEL};
    font-weight: 500;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px; top: 0px;
    padding: 0 4px;
    color: {TEXT_DIM};
    background: {BG_PANEL};
}}
QMenu {{
    background: {BG_PANEL};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{ padding: 6px 24px; border-radius: 4px; }}
QMenu::item:selected {{ background: {SELECTION}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}

/* ---------- 状态栏 / 进度条 ---------- */
QStatusBar {{
    background: {BG_PANEL};
    border-top: 1px solid {BORDER};
    color: {TEXT_DIM};
}}
QStatusBar::item {{ border: none; }}
QProgressBar {{
    background: {BG_INPUT};
    border: 1px solid {BORDER};
    border-radius: 5px;
    text-align: center;
    color: {TEXT};
    min-height: 14px; max-height: 14px;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}

/* ---------- 复选框 ---------- */
QCheckBox {{ spacing: 6px; background: transparent; }}
QCheckBox::indicator {{
    width: 15px; height: 15px;
    border: 1px solid #4a5058;
    border-radius: 3px;
    background: {BG_INPUT};
}}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}

/* ---------- 提示 ---------- */
QToolTip {{
    background: {BG_RAISED};
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 4px 8px;
    border-radius: 4px;
}}
QLabel {{ background: transparent; }}
QLabel[class="dim"] {{ color: {TEXT_DIM}; }}
QLabel[class="accent"] {{ color: {ACCENT}; }}
QLabel[class="warn"] {{ color: {WARNING}; }}
QLabel[class="title"] {{ font-size: 15px; font-weight: 600; }}
QFrame#metaBar {{
    background: {BG_PANEL};
    border: 1px solid {BORDER};
    border-radius: 6px;
}}
"""


def apply_theme(app) -> None:
    app.setStyleSheet(QSS)
