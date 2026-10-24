# -*- coding: utf-8 -*-
"""打印服务启用图文指引：按当前系统给出
方法一（系统界面逐步操作 + 步骤示意图） / 方法二（管理员命令行，可一键复制）。"""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QScrollArea,
                               QTabWidget, QTextEdit, QVBoxLayout, QWidget)

from ..core import printers, spooler_guide
from . import theme


def _wrap(text: str, fm: QFontMetrics, width: int) -> list[str]:
    lines = []
    for para in text.split("\n"):
        cur = ""
        for ch in para:
            if fm.horizontalAdvance(cur + ch) > width:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        lines.append(cur)
    return lines


class StepDiagram(QWidget):
    """步骤示意图：编号圆点 + 步骤文字 + 「服务属性窗口」关键界面示意"""

    def __init__(self, guide: dict, parent=None):
        super().__init__(parent)
        self.guide = guide
        self.setMinimumHeight(640)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        fm = QFontMetrics(self.font())
        y = 16
        # ---- 步骤列表 ----
        for i, step in enumerate(self.guide["gui_steps"], start=1):
            circle_cy = y + fm.height() // 2
            # 步骤文字（先画，编号圆后画以压住线头）
            p.setPen(QColor(theme.TEXT))
            p.setFont(self.font())
            lines = _wrap(step, fm, w - 60)
            text_h = len(lines) * (fm.height() + 3)
            for ln in lines:
                p.drawText(44, y, w - 60, fm.height(),
                           Qt.AlignmentFlag.AlignVCenter, ln)
                y += fm.height() + 3
            # 连接线：仅画到下一步骤圆心的淡色短线（不穿文字）
            if i < len(self.guide["gui_steps"]):
                next_cy = y + 12 + fm.height() // 2
                p.setPen(QPen(QColor(theme.BORDER), 1))
                p.drawLine(23, circle_cy + 14, 23, next_cy - 14)
            # 编号圆
            r = 13
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            p.drawEllipse(10, circle_cy - r, r * 2, r * 2)
            p.setPen(QColor("white"))
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.drawText(QRect(10, circle_cy - r, r * 2, r * 2),
                       Qt.AlignmentFlag.AlignCenter, str(i))
            y += 12
        # ---- 服务属性窗口示意 ----
        y += 8
        label = "关键一步：属性窗口长这样"
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT_DIM))
        p.drawText(10, y, w - 20, fm.height(), Qt.AlignmentFlag.AlignLeft, label)
        y += fm.height() + 8

        dlg_w = min(430, w - 20)
        dlg_h = 210
        p.setFont(self.font())
        # 窗口底与标题栏
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(QColor("#f0f0f0"))
        p.drawRect(10, y, dlg_w, dlg_h)
        p.setBrush(QColor("#e4e4e4"))
        p.fillRect(10, y, dlg_w, 26, QColor("#e4e4e4"))
        p.setPen(QColor("#333"))
        p.drawText(QRect(10, y, dlg_w, 26),
                   Qt.AlignmentFlag.AlignCenter,
                   "Print Spooler 的属性（本地计算机）")
        # 常规选项卡
        p.drawText(QRect(20, y + 32, 120, 20), Qt.AlignmentFlag.AlignLeft, "常规")
        p.setPen(QPen(QColor(theme.ACCENT), 2))
        p.drawLine(20, y + 52, 58, y + 52)
        # 启动类型行
        p.setPen(QColor("#333"))
        p.drawText(QRect(28, y + 66, 150, 20), Qt.AlignmentFlag.AlignVCenter,
                   "启动类型(E):")
        cb = QRect(150, y + 66, 170, 22)
        p.setPen(QColor("#777"))
        p.setBrush(QColor("white"))
        p.drawRect(cb)
        p.setPen(QColor("#111"))
        p.drawText(cb.adjusted(6, 0, -20, 0), Qt.AlignmentFlag.AlignVCenter, "自动")
        p.drawText(cb.adjusted(cb.width() - 16, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, "v")
        p.setPen(QColor(theme.SUCCESS))
        p.drawText(QRect(28, y + 96, 330, 18), Qt.AlignmentFlag.AlignVCenter,
                   "服务状态: 已停止   ← 点「启动」后变为「正在运行」")
        # 按钮组：启动（高亮）
        btns = [("启动", True, 30), ("停止", False, 100), ("暂停", False, 170)]
        for text, hi, bx in btns:
            b = QRect(bx, y + 122, 62, 24)
            p.setPen(QPen(QColor(theme.ACCENT) if hi else QColor("#888"), 2 if hi else 1))
            p.setBrush(QColor(theme.ACCENT) if hi else QColor("#f0f0f0"))
            p.drawRect(b)
            p.setPen(QColor("white") if hi else QColor("#222"))
            p.drawText(b, Qt.AlignmentFlag.AlignCenter, text)
        # 确定取消
        for text, bx in (("确定", dlg_w - 190), ("取消", dlg_w - 110)):
            b = QRect(bx, y + dlg_h - 34, 70, 24)
            p.setPen(QColor("#777"))
            p.setBrush(QColor("#f0f0f0"))
            p.drawRect(b)
            p.setPen(QColor("#222"))
            p.drawText(b, Qt.AlignmentFlag.AlignCenter, text)
        p.end()


class SpoolerGuideDialog(QDialog):
    """打印服务启用指引（图文两法）"""

    def __init__(self, parent=None, on_refresh=None):
        super().__init__(parent)
        self.on_refresh = on_refresh
        g = spooler_guide.guide_for()
        self.guide = g
        self.setWindowTitle("启用打印服务 · 图文指引")
        self.resize(720, 760)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        head = QLabel(f"检测到你的系统：{g['name']}（指引已按此系统定制；其他系统通用口令：Win+R → services.msc）")
        head.setProperty("class", "accent")
        head.setWordWrap(True)
        lay.addWidget(head)

        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        # 方法一：图形界面
        tab1 = QWidget()
        v1 = QVBoxLayout(tab1)
        v1.setContentsMargins(0, 8, 0, 0)
        t1 = QLabel("方法一：在系统界面上一步步操作（适合所有人）")
        t1.setProperty("class", "title")
        v1.addWidget(t1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(StepDiagram(g))
        v1.addWidget(sc, 1)
        tabs.addTab(tab1, "方法一：界面操作（图）")

        # 方法二：命令行
        tab2 = QWidget()
        v2 = QVBoxLayout(tab2)
        v2.setContentsMargins(0, 8, 0, 0)
        t2 = QLabel("方法二：管理员命令行（找不到设置入口 / 界面打不开时用这招）")
        t2.setProperty("class", "title")
        v2.addWidget(t2)
        open_title = QLabel("第 1 步 · 以管理员身份打开命令行窗口：")
        open_title.setProperty("class", "dim")
        v2.addWidget(open_title)
        for i, s in enumerate(g["admin_open"], start=1):
            v2.addWidget(QLabel(f"　{i}. {s}"))
        v2.addSpacing(6)
        v2.addWidget(QLabel("第 2 步 · 逐行输入下面的命令并回车（CMD 与 PowerShell 通用）："))
        self.cmd_box = QTextEdit()
        self.cmd_box.setReadOnly(True)
        self.cmd_box.setFont(QFont("Consolas", 10))
        self.cmd_box.setPlainText(g["cmd"].replace("\r\n", "\n"))
        self.cmd_box.setFixedHeight(86)
        v2.addWidget(self.cmd_box)
        row1 = QHBoxLayout()
        b_copy = QPushButton("复制 CMD 命令")
        b_copy.setProperty("class", "primary")
        b_copy.clicked.connect(lambda: self._copy(g["cmd"], b_copy, "已复制 CMD 命令"))
        row1.addWidget(b_copy)
        row1.addStretch(1)
        v2.addLayout(row1)
        v2.addSpacing(4)
        v2.addWidget(QLabel("如果你打开的是 PowerShell 窗口，也可以用这三条（效果相同）："))
        self.ps_box = QTextEdit()
        self.ps_box.setReadOnly(True)
        self.ps_box.setFont(QFont("Consolas", 10))
        self.ps_box.setPlainText(g["powershell"].replace("\r\n", "\n"))
        self.ps_box.setFixedHeight(86)
        v2.addWidget(self.ps_box)
        row2 = QHBoxLayout()
        b_copy2 = QPushButton("复制 PowerShell 命令")
        b_copy2.clicked.connect(lambda: self._copy(g["powershell"], b_copy2, "已复制 PowerShell 命令"))
        row2.addWidget(b_copy2)
        row2.addStretch(1)
        v2.addLayout(row2)
        v2.addSpacing(4)
        note = QLabel("注意：\n· " + "\n· ".join(g["cmd_notes"]))
        note.setProperty("class", "dim")
        note.setWordWrap(True)
        v2.addWidget(note)
        v2.addStretch(1)
        tabs.addTab(tab2, "方法二：命令行（可复制）")

        # 底部：一键提权 + 刷新
        bar = QHBoxLayout()
        self.b_auto = QPushButton("一键自动启用（屏幕会弹系统授权框，点「是」即可）")
        self.b_auto.setProperty("class", "primary")
        self.b_auto.clicked.connect(self._auto_enable)
        bar.addWidget(self.b_auto)
        b_done = QPushButton("我已启用，刷新检测")
        b_done.clicked.connect(self._refresh)
        bar.addWidget(b_done)
        b_close = QPushButton("关闭")
        b_close.clicked.connect(self.accept)
        bar.addStretch(1)
        bar.addWidget(b_close)
        lay.addLayout(bar)

    def _copy(self, text: str, btn: QPushButton, msg: str):
        QApplication.clipboard().setText(text)
        old = btn.text()
        btn.setText("√ " + msg)
        QTimer.singleShot(1600, lambda: btn.setText(old))

    def _auto_enable(self):
        if getattr(self, "_worker", None) and self._worker.isRunning():
            return
        self.b_auto.setEnabled(False)
        self.b_auto.setText("正在启用……请在系统弹窗中点【是】")
        from ..core.pipeline import SpoolerWorker
        self._worker = SpoolerWorker(self)

        def on_done(ok, m):
            self.b_auto.setEnabled(True)
            self.b_auto.setText("一键自动启用（屏幕会弹系统授权框，点「是」即可）")
            if self.on_refresh:
                self.on_refresh()
            if ok:
                QMessageBox.information(self, "启用成功", m)
                self.accept()
            else:
                QMessageBox.information(self, "未能启用", m + "\n\n可改用本页「方法二」的命令行。")

        self._worker.done.connect(on_done)
        self._worker.start()

    def _refresh(self):
        if self.on_refresh:
            self.on_refresh()
        st = printers.spooler_status()
        if st == "running":
            QMessageBox.information(self, "成功",
                                    "打印服务已运行，可以正常使用打印机功能了。")
            self.accept()
        else:
            QMessageBox.information(
                self, "还未生效",
                f"当前检测状态：{st}\n请确认上面的步骤已全部完成（两条命令都要执行），再刷新。")
