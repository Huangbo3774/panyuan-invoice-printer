# -*- coding: utf-8 -*-
"""主窗口：左侧票据列表（按差旅分组、支持拖拽调整）+ 右侧预览与元数据编辑
设计原则：用户在各环节的人工操作（补文件/改名/移动/排序/改字段）都被保留和
吸收，重新扫描/命名/分段时不会推倒重来。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid

import fitz
from PySide6.QtCore import QDate, QSize, QTimer, Qt, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QCheckBox, QComboBox,
                               QDateEdit, QDialog, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QFrame, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QProgressBar, QProgressDialog, QPushButton,
                               QScrollArea, QSplitter, QTextEdit, QToolBar,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..config import ALL_CATEGORIES, APP_NAME, APP_VERSION, Config
from ..core import applog, ledger, mailbox, pipeline, renamer, trip_grouper
from ..core.pipeline import PrintWorker, ScanWorker
from ..models import InvoiceItem, uid_for
from .mail_dialog import MailDialog, MailFetchThread
from .printer_dialog import PrinterDialog
from .settings_dialog import SettingsDialog


class TripTree(QTreeWidget):
    """支持内部拖拽调整顺序/换段的票据树"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragDropMode(QTreeWidget.DragDropMode.InternalMove)
        self.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)

    def drawBranches(self, painter, rect, index):
        """只给差旅分组画一个细箭头，不画默认树线（选中行更干净）"""
        from PySide6.QtCore import QRect
        sel = self.selectionModel()
        selected = bool(sel and sel.isSelected(index))
        if index.parent().isValid():
            if selected:                  # 盖住 Qt 在分支区画的焦点竖线，保持整行同色
                painter.fillRect(rect, QColor("#242f4f"))
            return
        if selected:
            painter.fillRect(rect, QColor("#242f4f"))
        from .icons import svg_icon
        name = "chevron-down" if self.isExpanded(index) else "chevron-right"
        ic = svg_icon(name, color="#8b95a8", size=14)
        r = QRect(rect.x() + (rect.width() - 14) // 2,
                  rect.y() + (rect.height() - 14) // 2, 14, 14)
        ic.paint(painter, r)

    def dropEvent(self, e):
        super().dropEvent(e)
        w = self.window()
        if isinstance(w, MainWindow):
            w.sync_tree_to_items()


class MetaBar(QFrame):
    """票据信息卡：三行布局，字段清楚不拥挤"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("metaBar")
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(14, 12, 14, 12)
        self._lay.setSpacing(10)

    def add_row(self, widgets, stretch_last=False, stretch=()):
        h = QHBoxLayout()
        h.setSpacing(8)
        n = len(widgets)
        for i, w in enumerate(widgets):
            h.addWidget(w, 1 if (i in stretch or (stretch_last and i == n - 1)) else 0)
        if not stretch and not stretch_last:
            h.addStretch(1)
        self._lay.addLayout(h)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = Config()
        self.items: list[InvoiceItem] = []
        self.pins: set[str] = set()
        self.trip_labels: dict[int, str] = {}   # 用户重命名的分组 {段号: 名称}
        self.scan_worker: ScanWorker | None = None
        self.print_worker: PrintWorker | None = None
        self._spooler_worker = None
        self.current: InvoiceItem | None = None
        self.current_page = 0
        self.zoom_mode = "fitw"
        self._loading_meta = False
        self.output_dir: str = ""
        self._scan_dir: str = ""
        self.mail_worker: MailFetchThread | None = None
        self._mail_pd: QProgressDialog | None = None
        self._mail_interactive = False
        self._mail_summary = ""
        self._suppress_nochange_info = False
        self.mail_download_dir = ""

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self._app_logo = self._load_app_logo()
        if not self._app_logo.isNull():
            self.setWindowIcon(self._app_logo)
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.resize(min(1320, int(avail.width() * 0.92)),
                       min(860, int(avail.height() * 0.92)))
        else:
            self.resize(1320, 860)
        self.setAcceptDrops(True)
        self._build_ui()
        self._load_session()
        QTimer.singleShot(2500, self._auto_check_update)   # 启动后静默检查更新
        QTimer.singleShot(6000, self._auto_mail_fetch)     # 启动后静默收邮箱（可关）

    # ================================================================ UI
    def _build_ui(self):
        tb = QToolBar()
        tb.setMovable(False)
        tb.setIconSize(QSize(18, 18))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        from .icons import svg_icon
        # 入口统一为「添加」：默认点一下就选文件夹（最常见操作），
        # 下拉里再选添加零散文件 / 手工登记票据
        from PySide6.QtWidgets import QToolButton as _AddBtn
        add_btn = _AddBtn(tb)
        a_folder = QAction(svg_icon("folder-plus"), "添加", add_btn)
        a_folder.setToolTip("添加文件夹 / 文件 / 从邮箱收取发票 / 手工登记，已有清单保留")
        a_folder.triggered.connect(self.act_scan)
        m = QMenu(add_btn)
        a_d = QAction(svg_icon("folder-plus"), "添加文件夹…（整个目录）", add_btn)
        a_d.triggered.connect(self.act_scan)
        a_f = QAction(svg_icon("file-plus-2"), "添加文件…（零散挑几个）", add_btn)
        a_f.triggered.connect(self.act_add_files)
        a_m = QAction(svg_icon("clipboard-plus"), "手工登记票据（无文件）…", add_btn)
        a_m.triggered.connect(self.act_add_manual)
        m.addAction(a_d)
        m.addAction(a_f)
        m.addSeparator()
        a_mail = QAction(svg_icon("mail"), "从邮箱收取发票…（QQ 邮箱）", add_btn)
        a_mail.triggered.connect(self.act_mail_fetch)
        a_mset = QAction(svg_icon("settings"), "邮箱收取设置…（授权码/存放位置）", add_btn)
        a_mset.triggered.connect(self.act_mail_settings)
        m.addAction(a_mail)
        m.addAction(a_mset)
        m.addSeparator()
        m.addAction(a_m)
        add_btn.setDefaultAction(a_folder)
        add_btn.setMenu(m)
        add_btn.setPopupMode(_AddBtn.ToolButtonPopupMode.MenuButtonPopup)
        add_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        tb.addWidget(add_btn)
        self._add_action(tb, "邮箱收取", self.act_mail_fetch,
                         "从 QQ 邮箱一键收取发票附件（只读，不删邮件，自动解压整理）",
                         icon="mail")
        self._add_action(tb, "重新分段", self.act_regroup,
                         "按最新日期/间隔重新切分差旅段（手动调整保留）",
                         icon="refresh-cw")
        tb.addSeparator()
        self._add_action(tb, "一键命名", self.act_rename,
                         "按模板直接重命名源文件并归档；你手动改过名/移动过的文件会被认领",
                         icon="wand-sparkles")
        self._add_action(tb, "生成台账", self.act_ledger, "生成 Excel 报销台账",
                         icon="file-spreadsheet")
        self.action_audit = self._add_action(
            tb, "发票齐全检查", self.act_audit,
            "检查交通是否闭环、住宿晚数是否覆盖、报销单金额与明细是否一致",
            icon="badge-check")
        tb.addSeparator()
        self._add_action(tb, "打印机设置", self.act_printers, "打印机中心：检测/连接/测试页",
                         icon="printer")
        # 一键打印：带下拉（唯一真实打印机/上次选择时自动直连，不弹选择框）
        from PySide6.QtWidgets import QToolButton
        btn_print = QToolButton(tb)
        a_print = QAction(svg_icon("play"), "一键打印", btn_print)
        a_print.setToolTip("按列表顺序 A4 实际大小打印。只有一台真实打印机或上次用过某台时自动直连；点右侧箭头可手动选")
        a_print.triggered.connect(lambda: self.act_print(manual=False))
        m_print = QMenu(btn_print)
        a_pick = QAction(svg_icon("printer"), "手动选择打印机…", btn_print)
        a_pick.setToolTip("给当前清单打印指定打印机（平时不用点，会自动选）")
        a_pick.triggered.connect(lambda: self.act_print(manual=True))
        m_print.addAction(a_pick)
        m_print.addSeparator()
        a_pdf = QAction(svg_icon("play"), "打印选中的文件…（直接挑几个 PDF 打，不用整理）", btn_print)
        a_pdf.triggered.connect(self.act_print_files_direct)
        m_print.addAction(a_pdf)
        a_dir = QAction(svg_icon("folder-open"), "打印文件夹里的文件…（按文件名顺序全部打）", btn_print)
        a_dir.triggered.connect(self.act_print_folder_direct)
        m_print.addAction(a_dir)
        m_print.addSeparator()
        a_exp = QAction(svg_icon("combine"), "导出选中差旅的 PDF…（每段一份：分组名_发票打印文件.pdf）", btn_print)
        a_exp.setToolTip("按差旅段各生成一份 A4 打印文件，存到输出目录")
        a_exp.triggered.connect(self.act_export_pdf)
        m_print.addAction(a_exp)
        a_exp2 = QAction(svg_icon("file-spreadsheet"), "导出文件夹的合并 PDF…（全部合成一份）", btn_print)
        a_exp2.setToolTip("选一个文件夹，把里面的 PDF 按文件名顺序合成一份 A4 PDF，发给别人直接打印")
        a_exp2.triggered.connect(self.act_export_folder_pdf)
        m_print.addAction(a_exp2)
        btn_print.setDefaultAction(a_print)
        btn_print.setMenu(m_print)
        btn_print.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        btn_print.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        tb.addWidget(btn_print)
        tb.addSeparator()
        self._add_action(tb, "输出目录", self.act_open_out, "打开输出文件夹",
                         icon="folder-open")
        self._add_action(tb, "设置", self.act_settings, "命名模板、分段间隔等",
                         icon="settings")
        self._add_action(tb, "关于", self.act_about, "作者与联系方式", icon="info")
        self._add_action(tb, "清空", self.act_clear, "清空当前清单（不动已生成的文件）",
                         icon="trash-2")
        self.addToolBar(tb)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter = splitter

        # ---------------- 左：票据清单（ZCode 式分组） ----------------
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(14, 12, 8, 10)
        lv.setSpacing(10)
        head = QHBoxLayout()
        t = QLabel("票据清单")
        t.setProperty("class", "title")
        self.summary = QLabel("未扫描（可把文件/文件夹直接拖进窗口）")
        self.summary.setProperty("class", "dim")
        head.addWidget(t)
        head.addStretch(1)
        head.addWidget(self.summary)
        lv.addLayout(head)

        # 局部小工具：搜索 / 类型筛选 / 展开・收起
        tools = QHBoxLayout()
        tools.setSpacing(8)
        self.edit_search = QLineEdit()
        self.edit_search.setPlaceholderText("搜索名称 / 类型 / 金额 / 日期 / 酒店")
        self.edit_search.setClearButtonEnabled(True)
        self.edit_search.addAction(svg_icon("search", color="#7f8ba1", size=15),
                                   QLineEdit.ActionPosition.LeadingPosition)
        self.edit_search.textChanged.connect(self._apply_filter)
        tools.addWidget(self.edit_search, 1)
        self.combo_filter = QComboBox()
        self.combo_filter.addItem("全部类型", "")
        for _cat in ALL_CATEGORIES:
            self.combo_filter.addItem(_cat, _cat)
        self.combo_filter.currentIndexChanged.connect(lambda _i: self._apply_filter())
        self.combo_filter.setMinimumWidth(104)
        tools.addWidget(self.combo_filter)
        from PySide6.QtWidgets import QToolButton as _TB
        self.btn_expand = _TB(); self.btn_expand.setText("展开")
        self.btn_expand.setProperty("class", "subtle")
        self.btn_expand.setToolTip("展开全部差旅分组")
        self.btn_expand.clicked.connect(lambda: self._expand_all(True))
        self.btn_collapse = _TB(); self.btn_collapse.setText("收起")
        self.btn_collapse.setProperty("class", "subtle")
        self.btn_collapse.setToolTip("收起全部差旅分组")
        self.btn_collapse.clicked.connect(lambda: self._expand_all(False))
        tools.addWidget(self.btn_expand)
        tools.addWidget(self.btn_collapse)
        lv.addLayout(tools)

        self.tree = TripTree()
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels(["文件名", "发票类型", "发票金额", "发生日期", "打印"])
        # 列宽：文件名吃满剩余空间；其余按完整表头固定宽度
        hdr = self.tree.header()
        hdr.setStretchLastSection(False)          # 末列（打印勾选）不吃余宽
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, w in ((1, 78), (2, 84), (3, 84), (4, 46)):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            hdr.resizeSection(col, w)
        hi = self.tree.headerItem()
        for col, al in ((1, Qt.AlignmentFlag.AlignCenter),
                        (2, Qt.AlignmentFlag.AlignRight),
                        (3, Qt.AlignmentFlag.AlignCenter),
                        (4, Qt.AlignmentFlag.AlignCenter)):
            hi.setTextAlignment(col, al | Qt.AlignmentFlag.AlignVCenter)
        self.tree.setIconSize(QSize(18, 18))
        self.tree.setAlternatingRowColors(True)
        self.tree.setIndentation(18)
        self.tree.itemSelectionChanged.connect(self.on_select)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.doubleClicked.connect(lambda: self._open_external())
        lv.addWidget(self.tree, 1)
        splitter.addWidget(left)

        # ---------------- 右：预览 + 元数据 ----------------
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 12, 14, 10)
        rv.setSpacing(10)

        rhead = QHBoxLayout()
        rt = QLabel("票据详情")
        rt.setProperty("class", "title")
        self.detail_hint = QLabel("修改即时生效")
        self.detail_hint.setProperty("class", "faint")
        rhead.addWidget(rt)
        rhead.addStretch(1)
        rhead.addWidget(self.detail_hint)
        rv.addLayout(rhead)

        meta = MetaBar()

        def lbl(s):
            b = QLabel(s)
            b.setProperty("class", "field")
            return b

        self.cmb_cat = QComboBox(); self.cmb_cat.addItems(ALL_CATEGORIES)
        self.cmb_cat.setMinimumWidth(86)
        self.cmb_cat.setToolTip("票据类型")
        self.spin_amount = QDoubleSpinBox(); self.spin_amount.setRange(0, 10_000_000)
        self.spin_amount.setDecimals(2); self.spin_amount.setPrefix("¥ ")
        self.spin_amount.setMinimumWidth(112)
        self.dt_date = QDateEdit(calendarPopup=True); self.dt_date.setDisplayFormat("yyyy-MM-dd")
        self.dt_date.setMinimumWidth(160)
        self.dt_date.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.dt_date.setDate(QDate.currentDate())
        self.dt_date.setToolTip("业务发生日期（乘车/乘机/入住日）")
        self.edit_content = QLineEdit(); self.edit_content.setPlaceholderText("票据内容，如：电子行程单 / 住宿费")
        self.cmb_form = QComboBox(); self.cmb_form.addItems(["电子发票", "纸质发票"])
        self.cmb_form.setToolTip("发票形式")
        self.cmb_form.setMinimumWidth(96)
        self.chk_print = QCheckBox("参与打印")
        self.chk_print.setToolTip("是否参与一键打印")

        self.edit_origin = QLineEdit(); self.edit_origin.setPlaceholderText("出发地")
        self.edit_origin.setMinimumWidth(80)
        self.edit_dest = QLineEdit(); self.edit_dest.setPlaceholderText("到达地")
        self.edit_dest.setMinimumWidth(80)
        self.edit_note = QLineEdit(); self.edit_note.setPlaceholderText("备注（写入台账）")

        # 三行：类型/金额/日期 ｜ 内容/备注 ｜ 形式/参与打印/行程；销售方自动识别只用于台账，不占编辑位
        meta.add_row([lbl("类型"), self.cmb_cat, lbl("金额"), self.spin_amount,
                      lbl("日期"), self.dt_date])
        meta.add_row([lbl("内容"), self.edit_content, lbl("备注"), self.edit_note],
                     stretch=(1, 3))
        meta.add_row([lbl("形式"), self.cmb_form, self.chk_print, lbl("行程"),
                      self.edit_origin, lbl("→"), self.edit_dest])
        rv.addWidget(meta)

        ptool = QHBoxLayout()
        ptool.setSpacing(8)
        self.page_label = QLabel("— / —")
        self.page_label.setProperty("class", "chip")
        b_prev = QPushButton(); b_prev.setProperty("class", "icon")
        b_prev.setIcon(svg_icon("chevron-left", size=16))
        b_prev.setFixedSize(32, 32); b_prev.setToolTip("上一页")
        b_prev.clicked.connect(lambda: self._nav_page(-1))
        b_next = QPushButton(); b_next.setProperty("class", "icon")
        b_next.setIcon(svg_icon("chevron-right", size=16))
        b_next.setFixedSize(32, 32); b_next.setToolTip("下一页")
        b_next.clicked.connect(lambda: self._nav_page(1))
        seg = QFrame()
        seg.setObjectName("segmented")
        sh = QHBoxLayout(seg)
        sh.setContentsMargins(3, 3, 3, 3)
        sh.setSpacing(2)
        self.btn_fitw = QPushButton("适应宽度")
        self.btn_fitw.setCheckable(True); self.btn_fitw.setAutoExclusive(True)
        self.btn_fitw.setChecked(True)
        self.btn_fitw.clicked.connect(lambda: self._set_zoom("fitw"))
        self.btn_100 = QPushButton("100%")
        self.btn_100.setCheckable(True); self.btn_100.setAutoExclusive(True)
        self.btn_100.clicked.connect(lambda: self._set_zoom("100"))
        sh.addWidget(self.btn_fitw); sh.addWidget(self.btn_100)
        self.btn_open = QPushButton("用系统阅读器打开")
        self.btn_open.clicked.connect(lambda: self._open_external())
        self.btn_recompute = QPushButton("重新识别本张")
        self.btn_recompute.clicked.connect(lambda: self._recompute_current())
        ptool.addWidget(self.page_label)
        ptool.addSpacing(2)
        ptool.addWidget(b_prev); ptool.addWidget(b_next)
        ptool.addSpacing(6)
        ptool.addWidget(seg)
        ptool.addStretch(1)
        self.btn_recompute.hide(); ptool.addWidget(self.btn_recompute)
        self.btn_open.hide(); ptool.addWidget(self.btn_open)
        rv.addLayout(ptool)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("previewScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview = QLabel(
            "<div style='text-align:center;'>"
            "<p style='font-size:15px;color:#aeb9cc;margin:0 0 8px 0;'>把发票文件夹拖进窗口</p>"
            "<p style='font-size:12px;color:#677287;margin:0;'>"
            "或点左上角「添加」选择文件夹 / 从邮箱收取 · 支持 PDF / OFD / 图片 / 压缩包"
            "</p></div>")
        self.preview.setObjectName("preview")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setWordWrap(True)
        self.scroll.setWidget(self.preview)
        rv.addWidget(self.scroll, 1)
        splitter.addWidget(right)

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([600, 600])          # 左右工作区默认等宽（首次显示后再等分一次）
        self.setCentralWidget(splitter)

        # 元数据联动（人工修改的字段永不自动覆盖）
        self.cmb_cat.currentTextChanged.connect(lambda v: self._meta_changed("category", v))
        self.spin_amount.valueChanged.connect(lambda v: self._meta_changed("amount", v))
        self.dt_date.dateChanged.connect(lambda d: self._meta_changed("date", d))
        self.edit_content.editingFinished.connect(
            lambda: self._meta_changed("content", self.edit_content.text()))
        self.cmb_form.currentTextChanged.connect(lambda v: self._meta_changed("invoice_form", v))
        self.chk_print.toggled.connect(lambda v: self._meta_changed("include_print", v))
        self.edit_origin.editingFinished.connect(
            lambda: self._meta_changed("origin", self.edit_origin.text()))
        self.edit_dest.editingFinished.connect(
            lambda: self._meta_changed("dest", self.edit_dest.text()))
        self.edit_note.editingFinished.connect(
            lambda: self._meta_changed("note", self.edit_note.text()))

        # ---------------- 状态栏 ----------------
        self.status_text = QLabel("就绪")
        self.progress = QProgressBar()
        self.progress.setFixedWidth(260)
        self.progress.hide()
        self.total_label = QLabel("")
        self.total_label.setProperty("class", "total")
        self.statusBar().addWidget(self.status_text, 1)
        self.statusBar().addPermanentWidget(self.total_label)
        self.statusBar().addPermanentWidget(self.progress)
        self._set_meta_enabled(False)          # 没选中票据时信息卡置灰

    @staticmethod
    def _load_app_logo():
        """应用图标：优先 assets/icon_128.png（磐远 Logo），回退程序绘制"""
        import os as _os
        here = _os.path.dirname(_os.path.abspath(__file__))
        for base in (here, _os.path.dirname(_os.path.dirname(here)),
                     _os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else here):
            p = _os.path.join(base, "assets", "icon_128.png")
            if _os.path.isfile(p):
                from PySide6.QtGui import QIcon
                return QIcon(p)
        from .icons import app_logo
        return app_logo(48)

    @staticmethod
    def _add_action(tb, text, slot, tip, icon=None):
        a = QAction(text, tb)
        if icon:
            from .icons import svg_icon
            a.setIcon(svg_icon(icon))
        a.setToolTip(tip)

        def run_checked():
            # 任何工具栏动作出错都弹框+写日志，绝不“点了没反应”
            try:
                slot()
            except Exception as e:                     # noqa: BLE001
                from ..core.applog import show_error
                show_error(tb.window(), f"「{text}」", e)

        a.triggered.connect(run_checked)
        tb.addAction(a)
        return a

    # ================================================================ 拖放导入
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls()]
        files = [p for p in paths if os.path.isfile(p)]
        dirs = [p for p in paths if os.path.isdir(p)]
        if not (files or dirs):
            return
        if not self.output_dir:
            QMessageBox.information(self, "先扫描", "请先「扫描文件夹」确定输出位置，再拖入文件")
            return
        if dirs:
            self._remember_scan_dir(dirs[0])
            self._start_worker(folder=dirs[0], extra_files=files)
        else:
            self._start_worker(files=files)

    # ================================================================ 扫描/追加
    def act_scan(self):
        hist = self.cfg.get("history_scan_dirs") or [""]
        d = QFileDialog.getExistingDirectory(self, "选择发票所在文件夹", hist[0])
        if not d:
            return
        self._remember_scan_dir(d)
        self._start_worker(folder=d)

    # ================================================================ 邮箱收取
    def _mail_ready(self) -> bool:
        return bool((self.cfg.get("mail_address") or "").strip()
                    and (self.cfg.get("mail_auth_enc") or "").strip())

    def act_mail_settings(self):
        MailDialog(self.cfg, self).exec()

    def act_mail_fetch(self):
        """一键收取：已配置就直接跑；第一次先弹一次邮箱设置。"""
        if self.mail_worker and self.mail_worker.isRunning():
            QMessageBox.information(self, "请稍候", "上一次邮箱收取还在进行中")
            return
        if not self._mail_ready():
            if MailDialog(self.cfg, self).exec() != QDialog.DialogCode.Accepted:
                return
        self._start_mail_fetch(interactive=True)

    def _start_mail_fetch(self, interactive: bool = True):
        if self.scan_worker and self.scan_worker.isRunning():
            if interactive:
                QMessageBox.information(self, "请稍候", "正在扫描整理，请稍后再收邮箱")
            return
        self._mail_interactive = interactive
        download_dir = (self.cfg.get("mail_download_dir")
                        or mailbox.default_download_dir())
        try:
            os.makedirs(download_dir, exist_ok=True)
        except OSError as e:
            QMessageBox.warning(self, "存放位置不可用",
                                f"无法创建邮箱收取目录：{download_dir}\n{e}")
            return
        self.mail_download_dir = download_dir
        self.mail_worker = MailFetchThread(
            self.cfg, download_dir, mailbox.default_index_path(), parent=self)
        if interactive:
            pd = QProgressDialog("正在连接邮箱…", "取消", 0, 0, self)
            pd.setWindowTitle("从邮箱收取发票")
            pd.setWindowModality(Qt.WindowModality.WindowModal)
            pd.setMinimumDuration(0)
            pd.setAutoClose(False)
            pd.canceled.connect(self.mail_worker.cancel)
            pd.show()
            self._mail_pd = pd
        self.mail_worker.progress.connect(self._mail_progress)
        self.mail_worker.done.connect(self._mail_done)
        self.mail_worker.failed.connect(self._mail_failed)
        self.mail_worker.finished.connect(self._mail_worker_finished)
        self.status_text.setText("正在从邮箱收取发票……（只读，不改已读、不删邮件）")
        self.mail_worker.start()

    def _mail_progress(self, i: int, n: int, msg: str):
        pd = self._mail_pd
        if pd is None:
            return
        if n > 0:
            pd.setRange(0, n)
            pd.setValue(i)
        pd.setLabelText(msg)

    def _close_mail_progress(self):
        pd, self._mail_pd = self._mail_pd, None
        if pd is not None:
            pd.close()
            pd.deleteLater()

    def _mail_worker_finished(self):
        w = self.sender()
        if self.mail_worker is w:
            self.mail_worker = None
        if w is not None:
            w.deleteLater()

    @staticmethod
    def _mail_result_text(res) -> str:
        parts = [f"检查 {res.messages} 封邮件", f"保存 {res.attachments} 个附件"]
        if res.duplicates:
            parts.append(f"跳过重复 {res.duplicates} 个")
        if res.encrypted:
            parts.append(f"{len(res.encrypted)} 个加密压缩包需手动解压")
        if res.failed:
            parts.append(f"{len(res.failed)} 个失败")
        if res.cancelled:
            parts.append("已取消（已下载的会保留）")
        return "，".join(parts)

    def _mail_done(self, res):
        self._close_mail_progress()
        summary = "邮箱收取完成：" + self._mail_result_text(res)
        if res.saved:
            if self.scan_worker and self.scan_worker.isRunning():
                self._mail_summary = ""
                self.status_text.setText(
                    summary + f"；附件已存到 {self.mail_download_dir}，"
                    "等当前扫描结束后再「添加」该文件夹即可")
            else:
                self._mail_summary = summary
                self.status_text.setText(summary + "；正在识别整理…")
                self._suppress_nochange_info = True
                self._start_worker(folder=self.mail_download_dir)
        else:
            self._mail_summary = ""
            self.status_text.setText(summary)
        if res.failed:
            applog.log_error("邮箱收取部分失败：\n" + "\n".join(res.failed))
        if self._mail_interactive:
            text = summary
            if res.failed:
                text += "\n\n失败明细（已写入 errors.log）：\n" + "\n".join(
                    res.failed[:5])
            if res.encrypted:
                text += "\n\n加密压缩包：\n" + "\n".join(res.encrypted[:5])
            QMessageBox.information(self, "邮箱收取", text)

    def _mail_failed(self, err: str):
        self._close_mail_progress()
        self.status_text.setText("邮箱收取失败：" + err.splitlines()[0])
        applog.log_error("邮箱收取失败：" + err)
        if self._mail_interactive:
            QMessageBox.critical(
                self, "邮箱收取失败",
                err + "\n\n可点「添加文件夹 ▾ → 邮箱收取设置…」检查邮箱、授权码和文件夹。")

    def _auto_mail_fetch(self):
        if not self.cfg.get("mail_auto_fetch", False):
            return
        if not self._mail_ready():
            return
        self._start_mail_fetch(interactive=False)

    def act_add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "选择要追加的文件夹")
        if d:
            if not self.output_dir:
                QMessageBox.information(self, "提示", "请先「扫描文件夹」确定输出位置")
                return
            self._start_worker(folder=d)

    def act_add_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "选择要追加的发票文件", "",
            "发票文件 (*.pdf *.ofd *.jpg *.jpeg *.png *.bmp *.webp *.zip *.7z *.rar);;所有文件 (*.*)")
        if files:
            if not self.output_dir:
                QMessageBox.information(self, "提示", "请先「扫描文件夹」确定输出位置")
                return
            self._start_worker(files=files)

    def _remember_scan_dir(self, d):
        hist = [d] + [x for x in self.cfg.get("history_scan_dirs", []) if x != d]
        self.cfg.set("history_scan_dirs", hist[:5])
        self._scan_dir = d
        self.cfg.save()

    def _start_worker(self, folder: str | None = None, files: list | None = None,
                      extra_files: list | None = None):
        if folder is None and not files:
            return
        if self.scan_worker and self.scan_worker.isRunning():
            QMessageBox.information(self, "请稍候", "上一次扫描还在进行中")
            return
        if not self.output_dir:
            base = folder or (files[0] if files else "")
            out = self.cfg.get("output_dir") or os.path.join(
                os.path.dirname(os.path.abspath(base)), "报销整理输出")
            self.output_dir = out
        self.cfg.set("last_output_dir", self.output_dir)
        self.cfg.save()

        self.progress.setRange(0, 0)
        self.progress.show()
        self.status_text.setText("正在扫描识别……（已有票据的人工修改会保留）")
        self.scan_worker = ScanWorker(
            self.output_dir, self.cfg, folder=folder,
            files=(files or []) + (extra_files or []),
            existing=self.items, parent=self)
        self.scan_worker.progress.connect(self._scan_progress)
        self.scan_worker.log.connect(lambda m: self.status_text.setText(m))
        self.scan_worker.done.connect(self._scan_done)
        self.scan_worker.failed.connect(self._scan_failed)
        self.scan_worker.start()

    def _scan_progress(self, i, n, msg):
        self.progress.setRange(0, max(n, 1))
        self.progress.setValue(i)

    def _scan_done(self, items, errors, stats):
        self.progress.hide()
        self.items = items
        trip_grouper.group_trips(self.items, self.cfg.get("trip_gap_days", 3),
                                 pinned_uids=self.pins)
        skipped_rename = False
        if self.cfg.get("scan_auto_rename", True):
            self.act_rename_silent()
        else:
            skipped_rename = True
        self.rebuild_tree()
        self._refresh_totals()
        parts = [f"新增 {stats.get('new', 0)} 张"]
        if stats.get("updated"):
            parts.append(f"更新 {stats['updated']} 张（内容有变化）")
        if stats.get("kept"):
            parts.append(f"保留 {stats['kept']} 张（未变化，含人工修改）")
        msg = "扫描完成：" + "，".join(parts)
        if errors:
            msg += f"；{len(errors)} 个问题文件"
        if skipped_rename:
            msg += "；已跳过自动命名——整理好后点「✏️ 一键命名」归档"
        issues = self._run_audit()
        self._update_audit_badge(len(issues))
        if issues:
            msg += f"；发票齐全检查发现 {len(issues)} 处疑似缺失（点「发票齐全检查」查看）"
        if self._mail_summary:
            msg = self._mail_summary + "；" + msg
            self._mail_summary = ""
        self.status_text.setText(msg)
        self._save_session()
        if (stats.get("new", 0) + stats.get("updated", 0) == 0 and not errors
                and not self._suppress_nochange_info):
            QMessageBox.information(self, "没有变化", "所选内容已在清单中且无变化。")
        self._suppress_nochange_info = False

    def _scan_failed(self, err):
        self.progress.hide()
        self._suppress_nochange_info = False
        self._mail_summary = ""
        QMessageBox.critical(self, "扫描失败", f"扫描过程出错：{err}")

    def act_add_manual(self):
        """手工登记一张没有电子文件的票据（纸质票），进台账、不参与打印"""
        if not self.output_dir:
            QMessageBox.information(self, "提示", "请先「扫描文件夹」确定输出位置")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("手工登记票据")
        form = QFormLayout(dlg)
        cat = QComboBox(); cat.addItems(ALL_CATEGORIES); cat.setCurrentText("出租车")
        amount = QDoubleSpinBox(); amount.setRange(0, 10_000_000); amount.setDecimals(2)
        dt = QDateEdit(calendarPopup=True); dt.setDate(QDate.currentDate())
        dt.setDisplayFormat("yyyy-MM-dd")
        content = QLineEdit(); content.setPlaceholderText("如 出租车票（可留空）")
        form_ = QComboBox(); form_.addItems(["纸质发票", "电子发票"])
        note = QLineEdit(); note.setPlaceholderText("备注（可选）")
        origin = QLineEdit(); origin.setPlaceholderText("出发地（可选）")
        dest = QLineEdit(); dest.setPlaceholderText("到达地（可选）")
        form.addRow("类型", cat); form.addRow("金额 ¥", amount); form.addRow("日期", dt)
        form.addRow("内容", content); form.addRow("形式", form_)
        form.addRow("出发地", origin); form.addRow("到达地", dest); form.addRow("备注", note)
        bb = QHBoxLayout()
        ok = QPushButton("登记"); ok.setProperty("class", "primary")
        cancel = QPushButton("取消")
        bb.addStretch(1); bb.addWidget(ok); bb.addWidget(cancel)
        form.addRow(bb)
        cancel.clicked.connect(dlg.reject)
        ok.clicked.connect(dlg.accept)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        it = InvoiceItem(uid=uid_for("manual:" + uuid.uuid4().hex), source_path="",
                         kind="manual")
        it.category = cat.currentText()
        it.amount = None if amount.value() == 0 else amount.value()
        it.date = dt.date().toPython()
        it.content = content.text().strip() or "发票"
        it.invoice_form = form_.currentText()
        it.note = note.text().strip()
        it.origin = origin.text().strip()
        it.dest = dest.text().strip()
        it.include_print = False
        it.edited = True
        it.manual_fields = {"amount", "date", "category", "content",
                            "invoice_form", "note", "origin", "dest"}
        self.items.append(it)
        trip_grouper.group_trips(self.items, self.cfg.get("trip_gap_days", 3),
                                 pinned_uids=self.pins)
        self.rebuild_tree()
        self._refresh_totals()
        self._save_session()
        self.status_text.setText(f"已手工登记：{it.display_name}")

    # ================================================================ 会话
    def _session_path(self) -> str:
        return os.path.join(self.output_dir, "_temp", "session.json") if self.output_dir else ""

    def _save_session(self):
        p = self._session_path()
        if not p:
            return
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            data = {"items": [it.to_dict() for it in self.items],
                    "pins": sorted(self.pins),
                    "trip_labels": {str(k): v for k, v in self.trip_labels.items()},
                    "last_scan_dir": self._scan_dir,
                    "output_dir": self.output_dir}
            with open(p, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            self.cfg.set("last_output_dir", self.output_dir)
            self.cfg.save()
        except OSError:
            pass

    def _load_session(self):
        out = self.cfg.get("last_output_dir", "")
        p = os.path.join(out, "_temp", "session.json") if out else ""
        if not (out and os.path.isfile(p)):
            return
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.items = [InvoiceItem.from_dict(d) for d in data.get("items", [])]
            self.pins = set(data.get("pins", []))
            self.trip_labels = {int(k): v for k, v in data.get("trip_labels", {}).items()}
            self.output_dir = data.get("output_dir", out)
            self._scan_dir = data.get("last_scan_dir", "")
            self.rebuild_tree()
            self._refresh_totals()
            self.status_text.setText(
                f"已恢复上次会话：{len(self.items)} 张票据（来自 {self._scan_dir or self.output_dir}）")
            # 自动选中第一张，预览区不空着
            for ti in range(self.tree.topLevelItemCount()):
                top = self.tree.topLevelItem(ti)
                if top.childCount():
                    self.tree.setCurrentItem(top.child(0))
                    break
        except Exception:
            pass

    def act_clear(self):
        if not self.items:
            return
        if QMessageBox.question(
                self, "清空列表",
                "清空当前清单？（已生成的输出文件不会被删除）"
        ) != QMessageBox.StandardButton.Yes:
            return
        self.items = []
        self.pins = set()
        self.current = None
        self.rebuild_tree()
        self._refresh_totals()
        self._save_session()
        self._set_meta_enabled(False)
        self.preview.setText("已清空")

    # ================================================================ 列表
    def rebuild_tree(self):
        from . import icons
        self.tree.clear()
        for ti, (label, members) in enumerate(
                trip_grouper.build_trip_tree(self.items, labels=self.trip_labels)):
            top = QTreeWidgetItem([label, "", "", "", ""])
            top.setSizeHint(0, QSize(0, 40))
            top.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            top.setTextAlignment(3, Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            top.setForeground(0, QColor("#f1f5fb"))
            top.setForeground(2, QColor("#c7d3ea"))
            top.setForeground(3, QColor("#8b97ad"))
            top.setIcon(0, icons.icon_group())
            top.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDropEnabled)
            top.setData(0, Qt.ItemDataRole.UserRole + 1, members[0].trip if members else -1)
            self.tree.addTopLevelItem(top)
            for it in members:
                name = it.display_name
                if name.lower().endswith(".pdf"):
                    name = name[:-4]           # 去掉 .pdf，把宽度留给关键内容
                child = QTreeWidgetItem([
                    name, "",
                    f"{it.amount:g}" if it.amount is not None else "?",
                    it.date.strftime("%m-%d") if it.date else "—",
                    ""])
                child.setSizeHint(0, QSize(0, 38))
                child.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                child.setTextAlignment(3, Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
                child.setTextAlignment(4, Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
                child.setToolTip(0, f"{it.display_name}\n{it.category} | {it.date} | ¥{it.amount}"
                                  + (f"\n{it.seller}" if it.seller else ""))
                child.setToolTip(1, it.category)          # 类型列仅图标，悬浮显示类型名
                child.setToolTip(3, it.date.strftime("%Y-%m-%d") if it.date else "")
                child.setIcon(1, icons.icon_for_item(it))
                child.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                               | Qt.ItemFlag.ItemIsUserCheckable
                               | Qt.ItemFlag.ItemIsDragEnabled)
                child.setCheckState(4, Qt.CheckState.Checked if it.include_print else Qt.CheckState.Unchecked)
                if it.kind == "manual":
                    child.setToolTip(0, "手工登记票据（无文件）")
                    for c in range(5):
                        child.setForeground(c, QColor("#6fc7c7"))
                elif it.convert_error and not it.pdf_path:
                    child.setToolTip(0, it.convert_error)
                    for c in range(5):
                        child.setForeground(c, QColor("#e0a84c"))
                child.setData(0, Qt.ItemDataRole.UserRole, it.uid)
                top.addChild(child)
            # 汇总报销单的金额来自明细，不能重复计入段合计
            detail_total = sum(m.amount or 0 for m in members if m.content != "报销单")
            top.setText(2, f"{detail_total:g}")
            top.setText(3, f"{len(members)}张")
            top.setExpanded(True)
        self.summary.setText(f"{len(self.items)} 张")
        self._apply_filter()

    # ------------------------------------------------ 列表筛选与展开
    def _expand_all(self, expand: bool):
        for ti in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(ti).setExpanded(expand)

    def _apply_filter(self):
        """搜索 + 类型筛选：名称/类型/金额/日期/销售方/行程 命中即显示；空分组隐藏"""
        q = self.edit_search.text().strip().lower() if hasattr(self, "edit_search") else ""
        cat = ""
        if hasattr(self, "combo_filter"):
            cat = self.combo_filter.currentData() or ""
        for ti in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(ti)
            visible = 0
            for ci in range(top.childCount()):
                ch = top.child(ci)
                it = next((x for x in self.items
                           if x.uid == ch.data(0, Qt.ItemDataRole.UserRole)), None)
                if it is None:
                    continue
                blob = " ".join([it.display_name, it.category, it.content, it.seller,
                                 it.origin, it.dest,
                                 f"{it.amount:g}" if it.amount is not None else "",
                                 it.date.strftime("%Y-%m-%d") if it.date else ""]).lower()
                ok = (not cat or it.category == cat) and (not q or q in blob)
                ch.setHidden(not ok)
                visible += 1 if ok else 0
            top.setHidden(visible == 0)
            top.setText(3, f"{visible}张" if visible != top.childCount()
                        else f"{top.childCount()}张")

    def sync_tree_to_items(self):
        """拖拽后：把树的结构（所在段/段内顺序）写回 items 并持久化"""
        for ti in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(ti)
            if top.childCount() == 0:
                continue
            first = next((x for x in self.items
                          if x.uid == top.child(0).data(0, Qt.ItemDataRole.UserRole)), None)
            trip_no = first.trip if first else 0
            if top.text(0).startswith("未分组"):
                trip_no = 999
            for ci in range(top.childCount()):
                uid = top.child(ci).data(0, Qt.ItemDataRole.UserRole)
                it = next((x for x in self.items if x.uid == uid), None)
                if it is None:
                    continue
                if it.trip != trip_no:
                    it.trip = trip_no
                    it.trip_manual = True   # 用户手动换段，重扫/重分段时保值
                it.order = ci
        self.rebuild_tree()
        self._save_session()
        self.status_text.setText("已按拖拽调整顺序/分组（打印与台账将按此顺序）")

    def _item_from_tree(self, tree_item: QTreeWidgetItem) -> InvoiceItem | None:
        uid = tree_item.data(0, Qt.ItemDataRole.UserRole)
        return next((it for it in self.items if it.uid == uid), None)

    def on_select(self):
        sel = self.tree.selectedItems()
        if not sel:
            return
        it = self._item_from_tree(sel[0])
        if it is None or it is self.current:
            return
        self.current = it
        self.current_page = 0
        self._load_meta(it)
        self._render_preview()

    def _set_meta_enabled(self, on: bool):
        for w in (self.cmb_cat, self.spin_amount, self.dt_date, self.edit_content,
                  self.cmb_form, self.chk_print, self.edit_origin,
                  self.edit_dest, self.edit_note):
            w.setEnabled(on)

    def _load_meta(self, it: InvoiceItem):
        self._set_meta_enabled(True)
        self._loading_meta = True
        self.cmb_cat.setCurrentText(it.category)
        self.spin_amount.setValue(it.amount if it.amount is not None else 0)
        self.dt_date.setDate(QDate(it.date.year, it.date.month, it.date.day) if it.date else QDate())
        self.edit_content.setText(it.content)
        self.cmb_form.setCurrentText(it.invoice_form)
        self.chk_print.setChecked(it.include_print)
        self.edit_origin.setText(it.origin)
        self.edit_dest.setText(it.dest)
        self.edit_note.setText(it.note)
        self.btn_recompute.setVisible(it.kind != "manual")
        self.btn_open.setVisible(bool(it.has_file))
        self._loading_meta = False

    def _meta_changed(self, field, value):
        if self._loading_meta or not self.current:
            return
        it = self.current
        it.edited = True
        if field != "include_print":
            it.manual_fields.add(field)   # 人工改过的字段，重扫/重识别不覆盖
        if field == "category":
            it.category = value
        elif field == "amount":
            it.amount = None if value == 0 and it.amount is None else value
        elif field == "date":
            it.date = value.toPython() if value.isValid() else None
        elif field == "content":
            it.content = value.strip() or "发票"
        elif field == "invoice_form":
            it.invoice_form = value
        elif field == "include_print":
            it.include_print = value
        elif field == "origin":
            it.origin = value.strip()
        elif field == "dest":
            it.dest = value.strip()
        elif field == "note":
            it.note = value.strip()
        sel = self.tree.selectedItems()
        if sel:
            sel[0].setToolTip(1, it.category)      # 类型列仅图标，悬浮展示
            sel[0].setText(2, f"{it.amount:g}" if it.amount is not None else "?")
            sel[0].setText(3, it.date.strftime("%m-%d") if it.date else "—")
            sel[0].setCheckState(4, Qt.CheckState.Checked if it.include_print else Qt.CheckState.Unchecked)
        self._refresh_totals()

    # ================================================================ 预览
    def _render_preview(self):
        it = self.current
        if not it:
            return
        if it.kind == "manual":
            self.preview.setText(f"手工登记票据（无文件）\n{it.category} | "
                                 f"{it.date} | ¥{it.amount if it.amount is not None else '?'}\n{it.note}")
            self.page_label.setText("— / —")
            return
        if not it.pdf_path or not os.path.isfile(it.pdf_path):
            self.preview.setText("该文件转换失败，无法预览\n（可在列表中右键查看原因）")
            self.btn_open.hide()
            return
        self.btn_open.show()
        try:
            doc = fitz.open(it.pdf_path)
        except Exception as e:
            self.preview.setText(f"预览失败：{e}")
            return
        self.current_page = min(self.current_page, len(doc) - 1)
        page = doc[self.current_page]
        self.page_label.setText(f"{self.current_page + 1} / {len(doc)}")
        # 按屏幕物理像素精确渲染（高DPI屏不再被Qt二次放大导致发虚）
        dpr = self.devicePixelRatioF()
        if self.zoom_mode == "fitw":
            # 预留竖向滚动条与边距，避免设图后滚动条出现导致宽度抖动
            target_w = max(200, self.scroll.viewport().width() - 38)
            zoom = (target_w * dpr) / max(page.rect.width, 1)
        else:
            zoom = (96 * dpr) / 72                                     # 100% 视觉尺寸
        zoom = min(max(zoom, 0.05), 8)
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride,
                     QImage.Format.Format_RGB888)
        pm = QPixmap.fromImage(img)
        pm.setDevicePixelRatio(dpr)
        self.preview.setPixmap(pm)
        doc.close()

    def _nav_page(self, delta):
        if self.current and self.current.pages > 1:
            self.current_page = max(0, min(self.current.pages - 1, self.current_page + delta))
            self._render_preview()

    def _set_zoom(self, mode):
        self.zoom_mode = mode
        if hasattr(self, "btn_fitw"):
            self.btn_fitw.setChecked(mode == "fitw")
            self.btn_100.setChecked(mode == "100")
        self._render_preview()

    def _open_external(self):
        path = None
        if self.current:
            for p in (self.current.final_path, self.current.pdf_path, self.current.source_path):
                if p and os.path.isfile(p):
                    path = p
                    break
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def showEvent(self, e):
        super().showEvent(e)
        if getattr(self, "_split_equal_done", False):
            return
        self._split_equal_done = True

        def _equal():
            total = max(2, self.splitter.width())
            self.splitter.setSizes([total // 2, total - total // 2])

        from PySide6.QtCore import QTimer as _QT
        _QT.singleShot(0, _equal)
        _QT.singleShot(120, _equal)      # 会话恢复/首帧布局后再校正一次

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.zoom_mode == "fitw" and self.current:
            self._render_preview()

    # ================================================================ 右键菜单
    def _tree_menu(self, pos):
        item = self.tree.itemAt(pos)
        if not item:
            return
        it = self._item_from_tree(item)
        menu = QMenu(self)
        if it is None:
            # ---- 分组（差旅段）右键 ----
            ti = self.tree.indexOfTopLevelItem(item)
            if ti < 0:
                return
            from . import icons
            menu.addAction(icons.icon_group(), "重命名分组…",
                           lambda: self._rename_group(ti))
            if ti > 0:
                menu.addAction("合并到上一分组", lambda: self._merge_group_up(ti))
            menu.addAction("只打印此分组…", lambda: self._print_group(ti))
            menu.addSeparator()
            menu.addAction("删除该分组（仅从清单移除，文件保留）",
                           lambda: self._delete_group(ti))
            menu.addAction("收起/展开此分组",
                           lambda: item.setExpanded(not item.isExpanded()))
        else:
            if it.has_file:
                menu.addAction("用系统阅读器打开", self._open_external)
                menu.addAction("打开所在文件夹", lambda: self._open_folder(it))
                menu.addAction("复制文件名", lambda: self._copy_name(it))
            if it.kind != "manual":
                menu.addAction("重新识别本张", lambda: self._recompute_item(it))
                if it.manual_fields:
                    menu.addAction("清除人工修改并重新识别",
                                   lambda: self._reset_and_recompute(it))
            menu.addSeparator()
            menu.addAction("从这里强制开新差旅段", lambda: self._pin_trip(it))
            if it.trip_manual:
                menu.addAction("取消手动分组（回到自动）", lambda: self._unpin_manual(it))
            if it.order is not None or it.trip_manual:
                menu.addAction("清除本张手动调整", lambda: self._clear_manual(it))
            menu.addSeparator()
            menu.addAction("从列表移除（不删除源文件/输出）", lambda: self._remove_item(it))
            if it.source_path and os.path.isfile(it.source_path):
                menu.addAction("删除源文件…（高危·进回收站可找回）",
                               lambda: self._delete_source(it))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    # ---- 分组操作 ----
    def _group_members(self, ti: int) -> list[InvoiceItem]:
        top = self.tree.topLevelItem(ti)
        if top is None:
            return []
        uids = [top.child(ci).data(0, Qt.ItemDataRole.UserRole)
                for ci in range(top.childCount())]
        byuid = {x.uid: x for x in self.items}
        return [byuid[u] for u in uids if u in byuid]

    def _rename_group(self, ti: int):
        from PySide6.QtWidgets import QInputDialog
        top = self.tree.topLevelItem(ti)
        trip_no = top.data(0, Qt.ItemDataRole.UserRole + 1)
        text, ok = QInputDialog.getText(self, "重命名分组",
                                        "分组名称（同步输出文件夹名）：",
                                        text=top.text(0))
        if not ok:
            return
        text = text.strip()
        if not text:
            self.trip_labels.pop(trip_no, None)
        else:
            self.trip_labels[trip_no] = text
        self.act_rename_silent()
        self.rebuild_tree()
        self._save_session()

    def _merge_group_up(self, ti: int):
        members = self._group_members(ti)
        if not members:
            return
        target = members[0].trip - 1
        if target < 0:
            return
        for m in members:
            m.trip = target
            m.trip_manual = True          # 手动指定，重分段保值
        self.act_rename_silent()
        self.rebuild_tree()
        self._refresh_totals()
        self._save_session()
        self.status_text.setText("已合并到上一分组（重新分段时会保留此手动调整）")

    def _print_group(self, ti: int):
        seq = [m for m in self._group_members(ti) if m.include_print and m.has_file]
        if not seq:
            QMessageBox.information(self, "提示", "此分组没有可打印的票据")
            return
        printer = self._choose_printer(manual=False)
        if not printer:
            return
        self._print_seq(seq, printer)

    # ---- 票据小工具 ----
    def _copy_name(self, it: InvoiceItem):
        from PySide6.QtWidgets import QApplication as _QApp
        _QApp.clipboard().setText(it.display_name)
        self.status_text.setText("已复制文件名")

    def _reset_and_recompute(self, it: InvoiceItem):
        it.manual_fields.clear()
        it.edited = False
        self._recompute_item(it)

    def _open_folder(self, it: InvoiceItem):
        for p in (it.final_path, it.pdf_path, it.source_path):
            if p and os.path.isfile(p):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(p)])
                return

    def _recompute_item(self, it: InvoiceItem):
        """重新识别：转换+自动字段刷新；人工改过的字段保持不变"""
        if not it.source_path or not os.path.isfile(it.source_path):
            QMessageBox.warning(self, "提示", "源文件已不存在，无法重新识别")
            return
        if not it.pdf_path:
            it.pdf_path = os.path.join(self.output_dir, "_temp", "pdf", f"{it.uid}.pdf")
        self.progress.setRange(0, 0)
        self.progress.show()
        self.status_text.setText(f"重新识别：{it.source_name}")
        QApplication.processEvents()
        try:
            pipeline.recognize_item(it, self.cfg)
        except Exception as e:
            QMessageBox.warning(self, "失败", f"识别失败：{e}")
        self.progress.hide()
        trip_grouper.group_trips(self.items, self.cfg.get("trip_gap_days", 3),
                                 pinned_uids=self.pins)
        self.act_rename_silent()
        self.rebuild_tree()
        self._refresh_totals()
        self._save_session()
        self.status_text.setText(f"已重新识别：{it.source_name}（人工修改过的字段未覆盖）")

    def _recompute_current(self):
        if self.current:
            self._recompute_item(self.current)

    def _pin_trip(self, it: InvoiceItem):
        self.pins.add(it.uid)
        self.act_regroup()

    def _unpin_manual(self, it: InvoiceItem):
        it.trip_manual = False
        it.trip = -1
        self.pins.discard(it.uid)
        self.act_regroup()

    def _clear_manual(self, it: InvoiceItem):
        it.order = None
        it.trip_manual = False
        self.act_regroup()

    def _delete_group(self, ti: int):
        """删除整个差旅分组：只从清单移除，源文件与已生成文件都保留"""
        top = self.tree.topLevelItem(ti)
        members = self._group_members(ti)
        if not members:
            return
        label = top.text(0) if top else "该分组"
        n = len(members)
        if QMessageBox.question(
                self, "删除分组",
                f"从清单移除分组「{label}」的 {n} 张票据？\n\n"
                "源文件与已生成的输出文件都会保留，可随时重新添加。"
        ) != QMessageBox.StandardButton.Yes:
            return
        uids = {m.uid for m in members}
        self.items = [x for x in self.items if x.uid not in uids]
        for u in uids:
            self.pins.discard(u)
        trip_no = top.data(0, Qt.ItemDataRole.UserRole + 1) if top else None
        if trip_no is not None:
            self.trip_labels.pop(trip_no, None)
        self.rebuild_tree()
        self._refresh_totals()
        self._update_audit_badge(len(self._run_audit()))
        self._save_session()
        self.status_text.setText(f"已从清单移除分组「{label}」（{n} 张，源文件保留）")

    def _delete_source(self, it: InvoiceItem):
        """高危：把这张发票的源文件移入回收站，并清理清单项与已生成文件"""
        src = it.source_path
        if not src or not os.path.isfile(src):
            QMessageBox.warning(self, "提示", "源文件已不存在，将从清单移除该票据。")
            self._remove_item(it)
            return
        note = ""
        if it.archive_origin:
            note = ("\n注意：该票据来自压缩包「" + os.path.basename(it.archive_origin) +
                    "」，删除解压副本后，重新添加该压缩包还会出现。")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("删除源文件（高危操作）")
        box.setText(f"确定删除这张发票的源文件吗？\n\n{it.display_name}\n{src}\n\n"
                    "文件将移入回收站（可从回收站恢复），同时移除清单中的票据"
                    "并清理已生成的文件。" + note)
        b_del = box.addButton("删除源文件", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not b_del:
            return
        self._do_delete_source(it)

    def _do_delete_source(self, it: InvoiceItem):
        from ..core.filesafe import recycle_file, remove_quietly
        ok = recycle_file(it.source_path) if it.source_path else False
        if it.source_path and not ok:
            QMessageBox.warning(self, "删除失败",
                                f"无法删除源文件（可能被其他程序占用）：\n{it.source_path}")
            return
        remove_quietly(it.final_path)      # 本软件生成的输出副本
        remove_quietly(it.pdf_path)        # 工作临时副本
        self.items = [x for x in self.items if x.uid != it.uid]
        self.pins.discard(it.uid)
        if self.current and self.current.uid == it.uid:
            self.current = None
            self.preview.setText("源文件已删除")
            self.btn_open.hide()
            self._set_meta_enabled(False)
        self.rebuild_tree()
        self._refresh_totals()
        self._update_audit_badge(len(self._run_audit()))
        self._save_session()
        self.status_text.setText(f"已删除源文件并移出清单：{it.display_name}")

    def _remove_item(self, it: InvoiceItem):
        self.items = [x for x in self.items if x.uid != it.uid]
        self.pins.discard(it.uid)
        if self.current and self.current.uid == it.uid:
            self.current = None
            self.preview.setText("已移除")
            self.btn_open.hide()
            self._set_meta_enabled(False)
        self.rebuild_tree()
        self._refresh_totals()
        self._save_session()

    # ================================================================ 命名/台账/分段
    def act_rename_silent(self) -> dict:
        return renamer.apply_renames(self.items, self.output_dir,
                                     self.cfg.get("name_template"),
                                     trip_labels=self.trip_labels)

    def act_rename(self):
        """一键命名：直接改源文件名（同目录、保留扩展名），再同步输出归档。
        改名前先关闭软件内预览；若源文件被别的程序打开占用，提示关闭后重试。"""
        if not self.items:
            QMessageBox.information(self, "提示", "请先扫描文件夹")
            return
        # 1) 先关闭当前打开的预览（释放文件句柄）
        self.current = None
        self.preview.clear()
        self.preview.setText("正在批量重命名源文件……")
        self.btn_open.hide()
        QApplication.processEvents()

        # 2) 批量改源文件名（被占用则提示关闭阅读器后重试）
        tpl = self.cfg.get("name_template")
        sstats = None
        while True:
            sstats = renamer.rename_sources(self.items, tpl)
            if not sstats["locked"]:
                break
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("有发票正被其他程序打开")
            box.setText("以下源文件被占用，暂时无法改名（请先关闭正在查看它的"
                        "PDF 阅读器 / WPS / 预览窗口，然后点「重试」）：\n\n"
                        + "\n".join(sstats["locked"][:10]))
            b_retry = box.addButton("重试", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("跳过这些文件", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is not b_retry:
                break

        # 3) uid 变了：把钉住的分组与台账标签引用同步过去
        uid_map = sstats.get("uid_map") or {}
        if uid_map:
            self.pins = {uid_map.get(u, u) for u in self.pins}

        # 4) 同步输出归档（_temp 工作副本 → 输出目录差旅文件夹）
        stats = self.act_rename_silent()
        self.rebuild_tree()
        self._refresh_totals()
        self._update_audit_badge(len(self._run_audit()))
        self._save_session()

        msg = [f"源文件已改名 {sstats['renamed']} 张（原目录直接改名，扩展名保留）"]
        if sstats["unchanged"]:
            msg.append(f"名字已符合模板 {sstats['unchanged']} 张")
        if sstats["failed"]:
            msg.append(f"失败 {sstats['failed']} 张")
            if sstats["locked"]:
                msg.append(f"被占用 {len(sstats['locked'])} 张（" +
                           "、".join(sstats["locked"][:3]) + "）")
        msg.append(f"输出归档 {stats['ok']} 张")
        if stats.get("adopted"):
            msg.append(f"认领你手动移动的文件 {stats['adopted']} 张")
        if stats.get("cleaned"):
            msg.append(f"清理失效旧文件 {stats['cleaned']} 个")
        QMessageBox.information(self, "一键命名完成", "，".join(msg) +
                                f"。\n输出目录：{self.output_dir}")

    def act_regroup(self, pinned=None):
        if not self.items:
            return
        if pinned:
            self.pins |= set(pinned)
        trip_grouper.group_trips(self.items, self.cfg.get("trip_gap_days", 3),
                                 pinned_uids=self.pins)
        self.act_rename_silent()
        self.rebuild_tree()
        self._update_audit_badge(len(self._run_audit()))
        self._save_session()

    def _refresh_totals(self):
        rows = ledger.dedupe_pairs(self.items)
        total = sum(it.amount or 0 for it in rows)
        self.total_label.setText(f"入账 {len(rows)} 条 · ¥{total:,.2f}")

    # ------------------------------------------------ 台账自检
    def _run_audit(self):
        from ..core.audit import audit_items
        return audit_items(self.items, self.trip_labels)

    def _update_audit_badge(self, n: int):
        act = getattr(self, "action_audit", None)
        if act is not None:
            act.setText(f"发票齐全检查({n})" if n else "发票齐全检查")

    def act_audit(self):
        if not self.items:
            QMessageBox.information(self, "提示", "请先添加发票文件夹")
            return
        issues = self._run_audit()
        self._update_audit_badge(len(issues))
        dlg = QDialog(self)
        dlg.setWindowTitle(f"发票齐全检查 · 发现 {len(issues)} 处疑似缺失")
        v = QVBoxLayout(dlg)
        v.setContentsMargins(14, 12, 14, 12)
        if not issues:
            v.addWidget(QLabel("✔ 未发现明显缺失：交通闭环、住宿晚数都已覆盖。"))
        else:
            tip = QLabel("以下为自动检查结果，仅供核对参考（可能因当天往返等合理情形误报）：")
            tip.setWordWrap(True)
            v.addWidget(tip)
            box = QTextEdit()
            box.setReadOnly(True)
            lines = []
            for it in issues:
                lines.append(f"[{it.kind}] {it.trip_label}")
                lines.append(f"    {it.message}")
            box.setPlainText("\n".join(lines))
            box.setMinimumSize(520, 300)
            v.addWidget(box, 1)
        bb = QHBoxLayout()
        b_ok = QPushButton("知道了")
        b_ok.setProperty("class", "primary")
        b_ok.clicked.connect(dlg.accept)
        bb.addStretch(1); bb.addWidget(b_ok)
        v.addLayout(bb)
        dlg.exec()

    def act_ledger(self):
        if not self.items:
            QMessageBox.information(self, "提示", "请先扫描文件夹")
            return
        self.act_rename_silent()
        try:
            path = ledger.generate_ledger(self.items, self.output_dir,
                                          self.cfg.get("subject_map"))
        except Exception as e:
            QMessageBox.critical(self, "失败", f"台账生成失败：{e}")
            return
        rows = ledger.dedupe_pairs(self.items)
        total = sum(it.amount or 0 for it in rows)
        box = QMessageBox(self)
        box.setWindowTitle("台账已生成")
        box.setText(f"已生成：{os.path.basename(path)}\n入账 {len(rows)} 条，合计 ¥{total:,.2f}\n"
                    "（顺序=列表当前顺序；手工登记票据已计入）")
        btn = box.addButton("打开文件", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def act_open_out(self):
        if self.output_dir and os.path.isdir(self.output_dir):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.output_dir))
        else:
            QMessageBox.information(self, "提示", "还没有输出目录（先扫描一次）")

    # ================================================================ 打印
    def act_printers(self):
        PrinterDialog(self.cfg, self).exec()

    def _run_spooler_enable(self):
        """一键启用打印服务：进度提示 → 完成后自动重试打印"""
        if self._spooler_worker and self._spooler_worker.isRunning():
            return
        from ..core.pipeline import SpoolerWorker
        self._spooler_worker = SpoolerWorker(self)
        self.progress.setRange(0, 0)
        self.progress.show()

        def on_msg(m):
            self.status_text.setText(m)

        def on_done(ok, m):
            self.progress.hide()
            if ok:
                QMessageBox.information(self, "启用成功", m + "\n\n继续执行打印。")
                self.act_print()
            else:
                box = QMessageBox(self)
                box.setWindowTitle("未能启用")
                box.setText(m)
                b_guide = box.addButton("查看图文指引", QMessageBox.ButtonRole.AcceptRole)
                box.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
                box.exec()
                if box.clickedButton() is b_guide:
                    self.act_printers()

        self._spooler_worker.msg.connect(on_msg)
        self._spooler_worker.done.connect(on_done)
        self._spooler_worker.start()

    def act_print(self, manual=False):
        if not self.items:
            QMessageBox.information(self, "提示", "请先扫描文件夹")
            return
        printable = [it for it in self.items if it.include_print and it.has_file]
        if not printable:
            QMessageBox.information(self, "提示", "没有可打印的票据（可勾选「参与打印」）")
            return
        printer = self._choose_printer(manual=manual)
        if not printer:
            return
        # 按树当前顺序（含手动拖拽排序与筛选无关）
        ordered = [m for _label, members in
                   trip_grouper.build_trip_tree(self.items, labels=self.trip_labels)
                   for m in members]
        by_uid = {it.uid: it for it in printable}
        seq = [by_uid[m.uid] for m in ordered if m.uid in by_uid]
        self._print_seq(seq, printer)

    def _choose_printer(self, manual=False) -> str | None:
        """选打印机：自动（唯一真实/上次选择）不弹框；否则弹选择框。返回 None=取消"""
        from ..core import printers as pp
        try:
            plist = pp.list_printers()
        except Exception as e:
            box = QMessageBox(self)
            box.setWindowTitle("无法枚举打印机")
            box.setText(f"{e}\n\n多半是打印服务未运行——点下面的按钮一键启用"
                        "（屏幕会弹系统授权框，点【是】即可）。")
            b_enable = box.addButton("一键启用打印服务", QMessageBox.ButtonRole.AcceptRole)
            b_center = box.addButton("打开打印机中心", QMessageBox.ButtonRole.ActionRole)
            box.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked is b_enable:
                self._run_spooler_enable()
            elif clicked is b_center:
                self.act_printers()
            return None

        # ---- 自动选打印机：唯一真实打印机 / 上次选择 → 直接用，不弹选择框 ----
        printer = None
        auto_reason = ""
        if not manual:
            printer = pp.pick_printer(plist, self.cfg.get("printer_name", ""))
            if printer:
                n_real = len(pp.real_printers(plist))
                auto_reason = "唯一可用打印机" if (
                    n_real == 1 and pp.real_printers(plist)[0]["name"] == printer
                ) else "上次使用的打印机"

        if printer is None:
            dlg = QDialog(self)
            dlg.setWindowTitle("选择打印机")
            v = QVBoxLayout(dlg)
            info = QLabel("A4 纸、实际大小、自动横竖版；列表顺序即打印顺序。")
            info.setWordWrap(True)
            v.addWidget(info)
            combo = QComboBox()
            # 真实打印机排前面，虚拟打印机（PDF/XPS/传真）排后面
            ordered = pp.real_printers(plist) + [p for p in plist
                                                 if pp.is_virtual_printer(p)]
            combo.addItems([p["name"] for p in ordered])
            default_name = self.cfg.get("printer_name", "")
            names = [combo.itemText(i) for i in range(combo.count())]
            if default_name in names:
                combo.setCurrentText(default_name)
            elif any(p["default"] for p in ordered):
                combo.setCurrentText(next(p["name"] for p in ordered if p["default"]))
            v.addWidget(combo)
            bb = QHBoxLayout()
            b_ok = QPushButton("开始打印"); b_ok.setProperty("class", "primary")
            b_cancel = QPushButton("取消")
            bb.addStretch(1); bb.addWidget(b_ok); bb.addWidget(b_cancel)
            v.addLayout(bb)
            b_cancel.clicked.connect(dlg.reject)
            b_ok.clicked.connect(dlg.accept)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return None
            printer = combo.currentText()
        else:
            self.status_text.setText(
                f"打印机：{printer}（{auto_reason}，自动直连）。更换：点「▶一键打印」右侧箭头 → 选择打印机打印…")
        self.cfg.set("printer_name", printer)
        self.cfg.save()
        return printer

    def _print_seq(self, seq: list[InvoiceItem], printer: str):
        """把 seq（已排序的票据）发送到打印机"""
        files = [(it.pdf_path, it.display_name) for it in seq]
        self._print_files(files, printer)

    # ---- 直接打印（独立工作流：不建清单、不改文件，拿来就打） ----
    @staticmethod
    def _natural_key(name: str):
        import re as _re
        return [int(t) if t.isdigit() else t.lower()
                for t in _re.split(r"(\d+)", name)]

    def act_print_files_direct(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "选择要打印的 PDF（按选择顺序打印）", "",
            "PDF 文件 (*.pdf)")
        if not files:
            return
        printer = self._choose_printer(manual=False)
        if not printer:
            return
        self._print_files([(f, os.path.basename(f)) for f in files], printer)

    def act_print_folder_direct(self):
        d = QFileDialog.getExistingDirectory(self, "选择要打印的文件夹（含子文件夹，按文件名顺序）")
        if not d:
            return
        pdfs = []
        for root, dirs, files in os.walk(d):
            dirs.sort(key=self._natural_key)
            for fn in sorted(files, key=self._natural_key):
                if fn.lower().endswith(".pdf"):
                    pdfs.append(os.path.join(root, fn))
        if not pdfs:
            QMessageBox.information(self, "提示", "该文件夹里没有 PDF 文件")
            return
        printer = self._choose_printer(manual=False)
        if not printer:
            return
        self._print_files([(f, os.path.basename(f)) for f in pdfs], printer)

    def _print_files(self, files: list[tuple[str, str]], printer: str):
        """把 [(pdf路径, 显示名)] 发送到打印机（清单打印与直接打印共用）"""
        pd = QDialog(self)
        pd.setWindowTitle(f"正在打印到 {printer}")
        pv = QVBoxLayout(pd)
        bar = QProgressBar(); bar.setRange(0, len(files))
        label = QLabel(""); label.setWordWrap(True)
        btn_stop = QPushButton("取消剩余")
        pv.addWidget(bar); pv.addWidget(label); pv.addWidget(btn_stop)
        pd.show()

        self.print_worker = PrintWorker(files, printer,
                                        self.cfg.get("print_dpi_cap", 600), self)
        names = [n for _p, n in files]

        def on_prog(i, n, msg):
            bar.setValue(i)
            label.setText(msg)

        def on_done(results, notes):
            pd.close()
            errs = [(d, e) for d, e in results if e and e != "已取消"]
            done = [d for d, e in results if not e]
            msg = f"已发送 {len(done)} 张到打印机。"
            for it in getattr(self, "items", []):
                if it.display_name in names and it.display_name in done:
                    it.printed = True
            if errs:
                msg += "\n\n失败：\n" + "\n".join(f"· {d}：{e}" for d, e in errs[:8])
            if notes:
                msg += "\n\n提示：" + "\n".join(sorted(set(notes))[:8])
            self._save_session()
            QMessageBox.information(self, "打印完成", msg)

        btn_stop.clicked.connect(self.print_worker.cancel)
        self.print_worker.progress.connect(on_prog)
        self.print_worker.done.connect(on_done)
        self.print_worker.start()

    def act_export_pdf(self):
        """按差旅段导出：每段一份 `分组名_发票打印文件.pdf`，存到输出目录"""
        if not self.items:
            QMessageBox.information(self, "提示", "请先添加发票文件夹")
            return
        if not any(it.include_print and it.has_file for it in self.items):
            QMessageBox.information(self, "提示", "没有可导出的票据（可勾选「参与打印」）")
            return
        from ..core.exportpdf import export_trips_pdfs
        dlg = QDialog(self)
        dlg.setWindowTitle("正在生成各差旅段的打印文件……")
        v = QVBoxLayout(dlg)
        bar = QProgressBar(); bar.setRange(0, 0)
        label = QLabel(""); label.setWordWrap(True)
        v.addWidget(bar); v.addWidget(label)
        dlg.show()
        QApplication.processEvents()
        try:
            made = export_trips_pdfs(self.items, self.output_dir,
                                     trip_labels=self.trip_labels)
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "导出失败", f"生成失败：{e}")
            return
        dlg.close()
        if not made:
            QMessageBox.information(self, "提示", "没有可导出的差旅段")
            return
        lines = [os.path.basename(p) for p in made]
        box = QMessageBox(self)
        box.setWindowTitle(f"已生成 {len(made)} 份差旅打印文件")
        box.setText("每段差旅一份（存到输出目录）：\n" + "\n".join("  · " + s for s in lines)
                    + "\n\n发给别人后用 PDF 阅读器打开，打印选「实际大小 / 100%」即可。")
        b_dir = box.addButton("打开输出目录", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is b_dir:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.output_dir))

    def act_export_folder_pdf(self):
        """选一个文件夹，把里面所有 PDF 按文件名顺序合并成一份 A4 PDF"""
        d = QFileDialog.getExistingDirectory(self, "选择要合并导出的文件夹（含子文件夹）")
        if not d:
            return
        pdfs = []
        for root, dirs, files in os.walk(d):
            dirs.sort(key=self._natural_key)
            for fn in sorted(files, key=self._natural_key):
                if fn.lower().endswith(".pdf"):
                    pdfs.append(os.path.join(root, fn))
        if not pdfs:
            QMessageBox.information(self, "提示", "该文件夹里没有 PDF 文件")
            return
        base = os.path.basename(os.path.normpath(d))
        default_name = os.path.join(os.path.dirname(os.path.normpath(d)),
                                    f"{base}_合并打印.pdf")
        path, _flt = QFileDialog.getSaveFileName(
            self, "保存合并 PDF", default_name, "PDF 文件 (*.pdf)")
        if not path:
            return
        from ..core.exportpdf import export_a4_pdf
        from ..models import InvoiceItem as _II
        fake_items = []
        for i, fp in enumerate(pdfs):
            it = _II(uid=f"f{i}", source_path=fp, kind="pdf")
            it.pdf_path = fp
            it.include_print = True
            fake_items.append(it)
        dlg = QDialog(self)
        dlg.setWindowTitle("正在合并 PDF……")
        v = QVBoxLayout(dlg)
        bar = QProgressBar(); bar.setRange(0, len(fake_items))
        label = QLabel(""); label.setWordWrap(True)
        v.addWidget(bar); v.addWidget(label)
        dlg.show()
        QApplication.processEvents()
        try:
            def _prog(i, n):
                bar.setValue(i)
                label.setText(f"正在合并：{i}/{n}")
                QApplication.processEvents()
            stats = export_a4_pdf(fake_items, path, progress=_prog)
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "导出失败", f"合并 PDF 失败：{e}")
            return
        dlg.close()
        box = QMessageBox(self)
        box.setWindowTitle("合并 PDF 已生成")
        box.setText(f"共 {stats['pages']} 页 A4（{len(fake_items)} 个文件）\n{path}\n\n"
                    "发给别人后用 PDF 阅读器打开，打印时选「实际大小 / 100%」即可。")
        b_open = box.addButton("打开文件", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is b_open:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def act_settings(self):
        SettingsDialog(self.cfg, self).exec()

    def act_about(self):
        from .about_dialog import AboutDialog
        AboutDialog(self).exec()

    # ------------------------------------------------ 在线更新（联网：只读取版本号）
    def _auto_check_update(self):
        """启动 2.5 秒后检查更新：24h 一次；下载完成后关闭软件自动安装重启"""
        try:
            if not self.cfg.get("auto_update", True):
                return
            import time as _t
            last = float(self.cfg.get("last_update_check", 0) or 0)
            if _t.time() - last < 86400:
                return
            from .update_flow import UpdateCheckThread, prompt_and_download, prompt_restart
            self._upd_thread = UpdateCheckThread(self)

            def on_found(meta):
                self.cfg.set("last_update_check", _t.time())
                self.cfg.save()
                if not meta:
                    return
                if meta.get("version") == self.cfg.get("skipped_version", ""):
                    return
                action, zip_path = prompt_and_download(self, meta, allow_skip=True)
                if action == "skip":
                    self.cfg.set("skipped_version", meta.get("version", ""))
                    self.cfg.save()
                    return
                if action == "downloaded" and zip_path:
                    if prompt_restart(self, zip_path, meta):
                        self.close()

            self._upd_thread.found.connect(on_found)
            self._upd_thread.start()
        except Exception:
            pass

    def _install_pending_update_on_exit(self):
        try:
            from ..core import updater
            pend = updater.pending_update()
            if pend:
                updater.apply_update(pend["zip"])
        except Exception:
            pass

    def closeEvent(self, e):
        if self.scan_worker and self.scan_worker.isRunning():
            self.scan_worker.wait(2000)
        if self.mail_worker and self.mail_worker.isRunning():
            self.mail_worker.cancel()
            self.mail_worker.wait(3000)
        if self.print_worker and self.print_worker.isRunning():
            self.print_worker.cancel()
            self.print_worker.wait(2000)
        self._save_session()
        self.cfg.save()
        self._install_pending_update_on_exit()     # 退出后由脚本替换并重启
        super().closeEvent(e)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    from ..core.applog import install_excepthook
    install_excepthook()          # 任何未捕获异常：弹框 + 写 errors.log
    from .theme import apply_theme
    apply_theme(app)

    # 磐远启动画面（OCR 等组件首次加载需数秒，splash 避免白屏感）
    splash = None
    from .about_dialog import _asset
    sp = _asset("splash_1440x1080.png")
    if sp:
        from PySide6.QtGui import QPixmap as _QPixmap
        from PySide6.QtWidgets import QSplashScreen
        sp_pm = _QPixmap(sp).scaled(
            560, 420, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        splash = QSplashScreen(sp_pm)
        splash.show()
        app.processEvents()

    w = MainWindow()
    if splash:
        splash.finish(w)
    w.show()
    return app.exec()
