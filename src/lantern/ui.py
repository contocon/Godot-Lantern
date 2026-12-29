"""Qt front end. Only the explicit launch action can execute a project."""

import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel,
    QSize,
    Qt,
    QThread,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QIcon,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QTableView,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import core, launch, service
from .reports import clean
from .safe_paths import local_path

ASSETS = (
    Path(sys._MEIPASS)
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parents[2]
) / "assets"
# PyInstaller puts icons in _internal, but ships editable examples beside the EXE.
BEACON = (
    Path(sys.executable).parent if getattr(sys, "frozen", False) else ASSETS.parent
) / "examples/beacon/project.godot"
GOLD = "#F5B95D"
BLUE = "#82AFFF"
GREEN = "#57C9A0"
RED = "#ED7272"
DIM = "#A4B0C3"
NAV = [
    ("dashboard", "项目概览", "Overview"),
    ("assets", "资源浏览", "Resources"),
    ("tree", "引用分析", "References"),
    ("trace", "运行追踪", "Runtime"),
    ("copy", "重复文件", "Duplicates"),
    ("diff", "快照对比", "Snapshots"),
    ("gear", "设置", "Settings"),
]
TAGS = {
    "history": ("历史曾加载", "Historical load", GOLD),
    "potential": ("潜在动态引用", "Potential dynamic reference", "#C4A4FF"),
    "loaded": ("已确认加载", "Loaded", GREEN),
    "attempt": ("仅尝试", "Attempt only", GOLD),
    "failed": ("加载失败", "Load failed", RED),
    "static": ("静态引用", "Static", BLUE),
    "dynamic": ("动态加载", "Dynamic", "#C4A4FF"),
    "review": ("待检查", "Review", GOLD),
    "limited": ("解析受限", "Limited", GOLD),
    "duplicate": ("重复资源", "Duplicate", "#F1AFA0"),
    "missing": ("文件缺失", "Missing", RED),
}
KINDS = dict(
    zip(
        [
            "Scene",
            "Resource",
            "Script",
            "Image",
            "Audio",
            "Model",
            "Shader",
            "Font",
            "Config",
            "Other",
        ],
        [
            "场景",
            "资源",
            "脚本",
            "图片",
            "音频",
            "模型",
            "着色器",
            "字体",
            "配置",
            "其他",
        ],
    )
)
STYLE = """
QWidget { color:#e8eaf0; font-size:13px; }
QMainWindow,QWidget#base,QDialog,QMenu,QScrollArea,QScrollArea > QWidget > QWidget { background:#111318; }
QFrame#rail,QFrame#bar,QFrame#foot { background:#171a21; }
QFrame#rail { border-right:1px solid #292f39; }
QFrame#bar { border-bottom:1px solid #292f39; }
QFrame#panel { background:#1d212a; border:1px solid #2b3240; border-radius:7px; }
QFrame#drop { background:#171a21; border:1px dashed #525c70; border-radius:8px; }
QLabel { background:transparent; border:none; }
QLabel#title { font-size:20px; font-weight:600; }
QLabel#sub { font-size:14px; font-weight:600; }
QLabel#note { color:#a4b0c3; font-size:12px; }
QLabel#brand { font-size:17px; font-weight:700; }
QPushButton,QLineEdit,QPlainTextEdit,QComboBox,QMenu { background:#1d212a; border:1px solid #343b48; border-radius:5px; padding:5px 10px; min-height:20px; }
QPushButton:hover,QMenu::item:selected { background:#303848; }
QPushButton:disabled,QComboBox:disabled { color:#727c8e; }
QPushButton#action:enabled { background:#f5b95d; color:#161a21; border-color:#f5b95d; font-weight:600; }
QPushButton#action:hover { background:#ffd081; }
QPushButton#nav { text-align:left; padding:8px 10px; border:none; background:transparent; color:#c6cfde; }
QPushButton#nav:hover { background:#212732; }
QPushButton#nav:checked { background:#382f25; color:#ffca7d; font-weight:600; }
QPushButton#nav:disabled { color:#6c798d; }
QComboBox:focus,QLineEdit:focus,QPlainTextEdit:focus { border-color:#82afff; }
QComboBox { padding-right:18px; }
QComboBox::drop-down { border:none; width:24px; }
QComboBox::down-arrow { image:url("ARROW"); width:14px; height:14px; }
QAbstractItemView { background:#161a21; alternate-background-color:#191e27; border:1px solid #2b313d; border-radius:5px; outline:0; selection-background-color:#283956; selection-color:white; }
QHeaderView::section,QTableCornerButton::section { background:#222832; color:#b8c4d6; border:none; padding:6px; text-align:left; }
QTreeWidget::item { padding:4px; }
QMenu::item { padding:6px 14px; }
QScrollBar { background:#151920; border:none; }
QScrollBar:vertical { width:11px; }
QScrollBar:horizontal { height:11px; }
QScrollBar::handle { background:#3b4556; border-radius:4px; min-height:22px; min-width:22px; }
QScrollBar::add-line,QScrollBar::sub-line { width:0; height:0; }
QProgressBar { border:0; background:#303848; border-radius:3px; }
QProgressBar::chunk { background:#f5b95d; border-radius:3px; }
QToolTip { background:#252b36; color:white; border:1px solid #455063; }
QSplitter::handle { background:#111318; }
""".replace("ARROW", (ASSETS / "arrow.svg").as_posix())


def size(n):
    for suffix in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024 or suffix == "TiB":
            return f"{n:,} B" if suffix == "B" else f"{n:,.1f} {suffix}"
        n /= 1024


def stamp(t):
    if not t:
        return "—"
    try:
        return datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OSError, OverflowError):
        return "—"


def requests(run):
    """Requested paths with neither a completion nor a failure in this run."""
    return (
        (set(run.get("requests", ())) | set(run.get("attempts", ())))
        - set(run["seen"])
        - set(run.get("failed", ()))
    )


def box(parent=None, h=False, m=0, g=8, style=""):
    frame = QFrame()
    frame.setObjectName(style)
    layout = (QHBoxLayout if h else QVBoxLayout)(frame)
    layout.frame = frame  # keep unparented containers alive until inserted
    layout.setContentsMargins(m, m, m, m)
    layout.setSpacing(g)
    if parent is not None:
        parent.addWidget(frame)
    return layout


def _tip(value):
    # Qt tooltips auto-detect rich text. Keep markup-like names in plain cells.
    text = str(value)
    return "" if "<" in text or ">" in text else text


def label(parent, s, style="", wrap=False):
    w = QLabel()
    w.setTextFormat(Qt.PlainText)
    w.setText(s)
    w.setObjectName(style)
    w.setWordWrap(wrap)
    parent.addWidget(w)
    return w


def button(parent, s, fn, icon="", style=""):
    w = QPushButton(s)
    w.setCursor(Qt.PointingHandCursor)
    w.setObjectName(style)
    if icon:
        w.setIcon(QIcon(str(ASSETS / (icon + ".svg"))))
        w.setIconSize(QSize(18, 18))
    w.clicked.connect(lambda: fn())
    parent.addWidget(w)
    return w


def combo(parent, names=(), stretch=0):
    w = QComboBox()
    w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    w.addItems(names)
    parent.addWidget(w, stretch)
    return w


def scroll(parent):
    area = QScrollArea()
    area.setFrameShape(QFrame.NoFrame)
    area.setWidgetResizable(True)
    parent.addWidget(area, 1)
    body = box()
    area.setWidget(body.parentWidget())
    return body


class Job(QThread):
    progress = Signal(int, int)
    result = None
    error = ""

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.result = self.fn(self.progress.emit, self.isInterruptionRequested)
        except InterruptedError:
            pass
        except Exception as e:  # noqa: BLE001 - surface worker failures in the GUI
            self.error = str(e) or type(e).__name__


class Rows(QAbstractTableModel):
    """Sort and search indices only, format visible cells on demand."""

    def __init__(self, cols):
        super().__init__()
        self.cols = cols
        self.items = []
        self.order = None

    def reset(self, items):
        self.beginResetModel()
        self.items = items
        self.arrange()
        self.endResetModel()

    def arrange(self):
        if self.order:
            col, desc = self.order
            self.items.sort(key=lambda row: row[col], reverse=desc)

    def sort(self, col, order):
        self.order = (col, order == Qt.DescendingOrder) if col >= 0 else None
        self.reset(self.items)

    def rowCount(self, parent=None):
        return len(self.items) if parent is None or not parent.isValid() else 0

    def columnCount(self, parent=None):
        return len(self.cols)

    def headerData(self, i, orient, role):
        if role == Qt.DisplayRole and orient == Qt.Horizontal:
            return self.cols[i][0]

    def data(self, i, role):
        if not i.isValid():
            return
        col = i.column()
        row = self.items[i.row()]
        value = row[col]
        if role == Qt.ForegroundRole:
            return QColor(
                row[-1]
                if col == 2 or row[-1] == RED
                else ("#dde6f3" if not col else "#bac6d8")
            )
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            if role == Qt.ToolTipRole:
                return _tip(value)
            if not col and value.startswith(".godot/imported/"):
                # Keep the filename visible when a long import hash is elided.
                return "…/" + value.removeprefix(".godot/imported/")
            fmt = self.cols[col][2:]
            return fmt[0](value) if fmt else value


class Grid(QWidget):
    def __init__(self, owner, parent, cols, filters=None):
        super().__init__()
        parent.addWidget(self, 1)
        self.owner = owner
        self.rows = []
        t = owner.t
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row = box(lay, True)
        self.search = QLineEdit()
        self.search.setPlaceholderText(t("搜索路径或关键词", "Search path or keyword"))
        self.search.setClearButtonEnabled(True)
        row.addWidget(self.search, 1)
        self.filter = combo(row)
        self.filter.setMinimumWidth(122)
        self.count = label(row, "", "note")
        self.model = Rows(cols)
        self.table = w = QTableView()
        lay.addWidget(w, 1)
        w.setModel(self.model)
        w.setShowGrid(False)
        w.setAlternatingRowColors(True)
        w.setSelectionBehavior(QAbstractItemView.SelectRows)
        w.setSelectionMode(QAbstractItemView.ExtendedSelection)
        w.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        w.setTextElideMode(Qt.ElideMiddle)
        w.setWordWrap(False)
        w.verticalHeader().hide()
        w.verticalHeader().setDefaultSectionSize(32)
        header = w.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSortIndicator(-1, Qt.AscendingOrder)
        header.setStretchLastSection(True)
        for i, c in enumerate(cols):
            w.setColumnWidth(i, c[1])
        w.setSortingEnabled(True)
        w.doubleClicked.connect(lambda i: owner.inspect(self.model.items[i.row()][0]))
        w.setContextMenuPolicy(Qt.CustomContextMenu)
        w.customContextMenuRequested.connect(
            lambda p: owner.context(w, p, self.paths())
        )
        QShortcut(
            QKeySequence.Copy, w, activated=lambda: owner.copy_paths(self.paths())
        )
        self.search.textChanged.connect(self.refresh)
        self.filter.currentIndexChanged.connect(self.refresh)
        self.filters(filters)

    def filters(self, filters):
        c = self.filter
        old = c.currentData()
        c.blockSignals(True)
        c.clear()
        c.addItem(self.owner.t("全部", "All"), "")
        for key, name in (filters or {}).items():
            c.addItem(name, key)
        c.setCurrentIndex(max(0, c.findData(old)))
        c.blockSignals(False)
        c.setVisible(bool(filters))

    def paths(self):
        return [
            self.model.items[i.row()][0]
            for i in self.table.selectionModel().selectedRows()
        ]

    def fill(self, rows):
        # Each row ends with a filter key collection and its accent color.
        self.rows = rows
        self.refresh()

    def refresh(self):
        f = self.filter.currentData()
        q = self.search.text().casefold().strip()
        aliases = self.owner.aliases_by_entry
        out = [
            r
            for r in self.rows
            if (not f or f in r[-2])
            and (
                not q
                or any(q in str(v).casefold() for v in r[:-1])
                or any(q in name.casefold() for name in aliases.get(r[0], ()))
            )
        ]
        self.model.reset(out)
        self.count.setText(f"{len(out):,} / {len(self.rows):,}")


class Window(QMainWindow):
    job = None
    root = ""
    raw = None
    data = None
    chosen = None
    busy = False

    def __init__(self):
        super().__init__()
        self.aliases_by_entry = {}
        self.db = service.Store()
        self.en = self.db.setting("language", "zh") == "en"
        bounds = self.screen().availableGeometry()
        self.resize(min(1190, bounds.width() - 28), min(740, bounds.height() - 48))
        self.unchecked = set()
        self.setMinimumSize(790, 420)
        self.setAcceptDrops(True)
        self.build()
        QShortcut(QKeySequence.Open, self, activated=self.open_file)
        QShortcut(QKeySequence("F5"), self, activated=self.scan)

    def t(self, zh, en):
        return en if self.en else zh

    @property
    def packed(self):
        return self.raw is not None and self.raw.get("format") == "pck"

    def kind(self, k):
        return k if self.en else KINDS.get(k, k)

    def tag(self, k):
        return TAGS[k][int(self.en)]

    def build(self):
        self.busy = True
        t = self.t
        self.setWindowTitle("Godot Lantern   /   " + t("提灯 v0.5.0 Beta", "v0.5.0 Beta"))
        outer = box(h=True, g=0, style="base")
        self.setCentralWidget(outer.parentWidget())
        self.setStyleSheet(STYLE)
        rail = box(outer, m=11, g=5, style="rail")
        rail.parentWidget().setFixedWidth(158 if self.en else 145)
        logo = box(rail, True, g=4)
        label(logo, "").setPixmap(QIcon(str(ASSETS / "lantern.svg")).pixmap(34, 34))
        label(logo, "Lantern", "brand")
        logo.addStretch()
        rail.addSpacing(14)
        self.nav = []
        for i, (icon, zh, en) in enumerate(NAV):
            if i == 6:
                rail.addStretch()
            w = button(rail, "   " + t(zh, en), lambda i=i: self.go(i), icon, "nav")
            w.setCheckable(True)
            self.nav.append(w)
        button(rail, t("English", "简体中文"), self.language, "globe")
        label(rail, "0.5.0 Beta", "note")
        main = box(outer, g=0)
        bar = box(main, True, 12, 7, "bar")
        self.projects = combo(bar, stretch=1)
        self.projects.setMinimumWidth(84)
        self.projects.setMaxVisibleItems(10)
        self.projects.activated.connect(
            lambda i: self.open_project(self.projects.itemData(i))
        )
        self.openbtn = button(bar, t("打开", "Open"), self.open_file, "folder")
        self.openbtn.setToolTip(t("打开工程或 PCK 发行包", "Open project or PCK"))
        self.scanbtn = button(bar, t("重新扫描", "Rescan"), self.scan, "refresh")
        self.playbtn = button(
            bar, t("试玩并分析", "Play && analyze"), self.play, "play", "action"
        )
        self.outbtn = button(bar, t("导出报告", "Export"), self.export, "export")
        self.stack = QStackedWidget()
        main.addWidget(self.stack, 1)
        foot = box(main, True, 5, 8, "foot")
        self.status = label(foot, "", "note")
        self.status.setMinimumWidth(0)
        self.status.setMaximumWidth(520)
        foot.setStretchFactor(self.status, 1)
        foot.addStretch()
        self.meter = QProgressBar()
        self.meter.setTextVisible(False)
        self.meter.setFixedSize(120, 6)
        foot.addWidget(self.meter)
        self.stop = button(foot, t("取消", "Cancel"), self.cancel)
        label(
            foot, t("离线   /   本地数据库  ", "Offline   /   Local database  "), "note"
        )
        self.pages = []
        for i, (_, zh, en) in enumerate(NAV):
            page = box(m=16, g=10)
            title = box(page, True)
            label(title, t(zh, en), "title")
            title.addStretch()
            self.pages.append((page, title))
            self.stack.addWidget(page.parentWidget())
        self.welcome()
        self.overview()
        self.browser()
        self.references()
        self.runtime()
        self.duplicates()
        self.snapshots()
        self.settings()
        self.recent()
        if self.data:
            self.update_pages()
        self.busy = False
        self.controls()
        self.go(0)
        self.status.setText(t("  就绪", "  Ready"))

    def go(self, i):
        if i != 6 and not self.data:
            i = 7
        self.stack.setCurrentIndex(i)
        for j, w in enumerate(self.nav):
            w.setChecked(j == i or (i == 7 and j == 0))

    def language(self):
        if not self.job:
            current = self.stack.currentIndex()
            self.en = not self.en
            self.db.set_setting("language", "en" if self.en else "zh")
            pending_engine = self.engine.text()
            pending_exclusions = self.exclusions.toPlainText()
            enhanced = self.enhanced.isChecked()
            self.build()
            self.enhanced.setChecked(enhanced)
            self.engine.setText(pending_engine)
            self.exclusions.setPlainText(pending_exclusions)
            self.go(current)

    def welcome(self):
        t = self.t
        page = box(m=28)
        self.stack.addWidget(page.parentWidget())
        row = box(page, True)
        row.addStretch()
        drop = box(row, m=26, g=14, style="drop")
        drop.parentWidget().setMaximumSize(590, 380)
        row.addStretch()
        drop.addStretch()
        logo = label(drop, "")
        logo.setPixmap(QIcon(str(ASSETS / "lantern.svg")).pixmap(64, 64))
        label(
            drop,
            t("打开 Godot 4 工程或发行包", "Open a Godot 4 project or PCK"),
            "title",
        )
        label(
            drop,
            t(
                "拖入工程目录、project.godot 或 .pck 文件。",
                "Drop a project folder, project.godot or .pck file here.",
            ),
        )
        actions = box(drop, True)
        self.choose = button(
            actions,
            t("选择工程或发行包", "Choose project or PCK"),
            self.open_file,
            style="action",
        )
        self.demo = button(
            actions,
            t("打开示例 · Beacon", "Open Beacon sample"),
            lambda: self.open_project(BEACON),
        )
        try:
            launch.regular(BEACON)
        except (OSError, ValueError):
            self.demo.hide()
        label(
            drop,
            t(
                "扫描无需安装 Godot。启动游戏前会请你确认。",
                "Scan without Godot. Running a project requires confirmation.",
            ),
            "note",
        )
        drop.addStretch()
        for i in range(drop.count()):
            if drop.itemAt(i).widget():
                drop.itemAt(i).setAlignment(Qt.AlignHCenter)

    def overview(self):
        t = self.t
        page, title = self.pages[0]
        self.info = label(title, "", "note")
        body = scroll(page)
        row = box(body, True, 14, 14, "panel")
        self.metrics = []
        for name, color in [
            (t("源文件总量", "Source size"), BLUE),
            (t("已观察占比", "Observed"), GREEN),
            (t("待检查", "Review"), GOLD),
            (t("理论可节省", "Potential savings"), "#D6B9FF"),
        ]:
            part = box(row, g=4)
            caption = label(part, name, "note")
            if not self.metrics:
                self.total_caption = caption
            v = label(part, "", "title")
            v.setStyleSheet(f"color:{color}")
            self.metrics.append((v, label(part, "", "note")))
        self.usage = box(body, g=5)
        self.cache = label(body, "", "note", True)
        self.alert = button(body, "", self.warning_details)
        self.alert.setMinimumWidth(1)
        row = box(body, True)
        label(row, t("最大资源  /  前 50", "Largest files  /  Top 50"), "sub")
        row.addStretch()
        button(row, t("浏览全部", "Browse all"), lambda: self.go(1))
        self.top = Grid(
            self,
            body,
            [
                (t("相对路径", "Relative path"), 335),
                (t("分类", "Kind"), 100),
                (t("大小", "Size"), 120, size),
                (t("状态", "Status"), 260),
            ],
        )
        self.top.filters({k: self.kind(k) for k in KINDS})
        self.top.setMinimumHeight(194)
        body.setStretchFactor(self.top, 1)

    def browser(self):
        t = self.t
        page, title = self.pages[1]
        button(
            title, t("查看详情", "Details"), lambda: self.inspect_selected(self.files)
        )
        self.kind_filter = combo(title)
        self.kind_filter.setMinimumWidth(110)
        self.kind_filter.currentIndexChanged.connect(self.filter_kind)
        self.files = Grid(
            self,
            page,
            [
                (t("相对路径", "Relative path"), 280),
                (t("大小", "Size"), 90, size),
                (t("状态", "Status"), 223),
                (t("分类", "Kind"), 80),
                (t("引用源", "Sources"), 82),
                (t("依赖", "Dependencies"), 80),
                (t("最近观察", "Latest"), 92),
                (t("修改时间", "Modified"), 166, stamp),
                ("UID", 170),
                (t("异常", "Issues"), 255),
            ],
        )
        label(
            page,
            t(
                "双击查看详情，右键复制路径或查看引用。",
                "Double-click for details. Right-click to copy or explore references.",
            ),
            "note",
            True,
        )

    def filter_kind(self):
        if self.busy or not self.data:
            return
        k = self.kind_filter.currentData()
        self.files.fill(
            [r for r in self.resource_rows if not k or r[3] == self.kind(k)]
        )

    def references(self):
        t = self.t
        page, title = self.pages[2]
        self.direction = combo(
            title, [t("依赖资源", "Dependencies"), t("引用来源", "Referenced by")]
        )
        self.direction.setMinimumWidth(155)
        self.direction.currentIndexChanged.connect(self.graph)
        row = box(page, True)
        self.target = combo(row, stretch=1)
        self.target.setEditable(True)
        self.target.setInsertPolicy(QComboBox.NoInsert)
        self.target.completer().setFilterMode(Qt.MatchContains)
        self.target.activated.connect(self.graph)
        self.target.lineEdit().returnPressed.connect(self.graph)
        button(row, t("查看", "Show"), self.graph)
        self.tree = w = QTreeWidget()
        page.addWidget(w, 1)
        w.setHeaderLabels([t("路径关系", "Reference tree"), t("状态", "Status")])
        w.header().setStretchLastSection(False)
        w.header().setSectionResizeMode(0, QHeaderView.Stretch)
        w.setColumnWidth(1, 200)
        w.itemExpanded.connect(self.expand)
        w.itemDoubleClicked.connect(lambda item, _: self.inspect(item.text(0)))
        w.setSelectionMode(QAbstractItemView.ExtendedSelection)
        w.setContextMenuPolicy(Qt.CustomContextMenu)
        w.customContextMenuRequested.connect(
            lambda p: self.context(w, p, [i.text(0) for i in w.selectedItems()])
        )
        label(
            page,
            t(
                "展开下一层查看间接关系。循环路径停止展开。",
                "Expand nodes to inspect indirect links. Cycles terminate the branch.",
            ),
            "note",
        )

    def graph(self):
        if self.busy or not self.data:
            return
        self.tree.clear()
        p = self.target.currentText()
        if p not in self.data["files"] and p not in self.data["missing"]:
            return
        self.tree.addTopLevelItem(self.branch(p, ()))
        self.tree.topLevelItem(0).setExpanded(True)

    def links(self, p):
        f = self.data["files"].get(p, {})
        return (
            f.get("refs", self.data["missing"].get(p, []))
            if self.direction.currentIndex()
            else f.get("deps", []) + self.broken.get(p, [])
        )

    def branch(self, p, parents):
        f = self.data["files"].get(p, {})
        desc = []
        if not f:
            desc.append(self.tag("missing"))
        if f.get("cycle") or p in parents:
            desc.append(self.t("循环", "Cycle"))
        if f.get("reachable") and self.raw.get("entry_known", not self.packed):
            desc.append(self.t("入口可达", "Reachable"))
        item = QTreeWidgetItem([p, " · ".join(desc)])
        item.setToolTip(0, _tip(p))
        item.setForeground(
            1, QColor(RED if not f else GOLD if f.get("cycle") else GREEN)
        )
        item.parents = parents
        if p not in parents and self.links(p):
            item.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        return item

    def expand(self, item):
        if item.childCount():
            return
        path = item.text(0)
        for p in self.links(path):
            item.addChild(self.branch(p, (*item.parents, path)))

    def runtime(self):
        page, title = self.pages[3]
        t = self.t
        self.enhanced = QCheckBox(t("自备探针", "Own probe"))
        title.addWidget(self.enhanced)
        self.testbtn = button(title, t("普通启动", "Launch"), self.launch)
        button(title, t("说明", "Help"), self.probe_help)
        self.importbtn = button(
            title, t("导入日志", "Import log"), lambda: self.launch(True), "folder"
        )
        self.runtime_hint = label(page, "", "note", True)
        self.enhanced.toggled.connect(self.trace_mode)
        self.trace_mode(False)
        split = QSplitter()
        page.addWidget(split, 1)
        left = box()
        split.addWidget(left.parentWidget())
        self.sessions = w = QTreeWidget()
        w.setHeaderLabels(
            [t("测试名称", "Test name"), t("确认", "Seen"), t("仅尝试", "Attempts")]
        )
        w.header().setStretchLastSection(False)
        w.header().setSectionResizeMode(0, QHeaderView.Stretch)
        w.setColumnWidth(1, 50)
        w.setColumnWidth(2, 72)
        w.setRootIsDecorated(False)
        left.addWidget(w, 1)
        w.currentItemChanged.connect(self.read_run)
        w.itemChanged.connect(self.select_runs)
        row = box(left, True)
        button(row, t("合并全部", "Merge all"), lambda: self.toggle_runs(True))
        button(row, t("仅此记录", "Only this"), lambda: self.toggle_runs(False))
        right = box()
        split.addWidget(right.parentWidget())
        self.runinfo = QPlainTextEdit()
        self.runinfo.setReadOnly(True)
        self.runinfo.setMaximumHeight(98)
        right.addWidget(self.runinfo)
        self.observed = Grid(
            self,
            right,
            [
                (t("资源路径", "Resource"), 250),
                (t("记录编号", "Run IDs"), 110),
                (t("证据", "Evidence"), 148),
            ],
            {
                "loaded": self.tag("loaded"),
                "history": self.tag("history"),
                "cached": t("缓存命中", "Cache hit"),
                "resident": t("退出时驻留", "Resident at exit"),
                "unmatched": t("未映射路径", "Unmapped paths"),
                "attempt": t("仅尝试", "Attempt only"),
                "failed": t("加载失败", "Load failed"),
            },
        )
        split.setSizes([265, 650])
        actions = box(page, True)
        self.merged = label(actions, "", "note", True)
        actions.setStretchFactor(self.merged, 1)
        self.reviewbtn = button(
            actions, t("查看待检查", "Review"), self.show_review, "assets"
        )

    def show_review(self):
        self.kind_filter.setCurrentIndex(0)
        self.files.search.clear()
        self.files.filter.setCurrentIndex(self.files.filter.findData("review"))
        self.go(1)
        self.files.table.scrollToTop()

    def review_reason(self, f):
        t = self.t
        if f.get("history") and not f["runs"]:
            return t(
                "旧版本曾加载此路径。请在当前版本复测相关场景。",
                "A previous version loaded this path. Retest the scene in this version.",
            )
        if f.get("review_reason") == "potential":
            return t(
                "脚本可以拼出此路径。试玩相应场景，核对实际加载结果。",
                "The script can build this path. Play the scene to check what loads.",
            )
        if f.get("review_reason") == "unreachable":
            return t(
                "从工程入口未找到引用链，所选试玩中也未观察到加载。",
                "No reference chain from the entry point or load in the selected runs.",
            )
        if f.get("review_reason") == "unobserved":
            return t(
                "缺少明确引用和运行记录。可再试玩相关场景，检查动态路径或工具用途。",
                "No clear reference or runtime evidence. Try the relevant scene and check dynamic paths or tooling.",
            )
        return ""

    def trace_mode(self, enabled):
        t = self.t
        self.playbtn.setText(
            t("运行追踪", "Runtime") if self.packed else t("试玩并分析", "Play && analyze")
        )
        self.playbtn.setToolTip(
            t("导入日志或选择同名程序", "Import logs or select the matching EXE")
            if self.packed
            else t(
                "自动准备带探针的临时副本，游戏退出后合并记录",
                "Prepare a temporary copy with a probe and merge results on exit",
            )
        )
        self.testbtn.setText(
            t("增强启动", "Launch +") if enabled else t("普通启动", "Launch")
        )
        self.importbtn.setText(
            t("导入日志和采样", "Import log + TSV")
            if enabled
            else t("导入日志", "Import log")
        )
        if self.packed:
            self.runtime_hint.setText(
                t(
                    "PCK 需在导出前接入探针。可导入同一局的日志和 TSV，或对已接入探针的可信副本使用增强启动。",
                    "For PCK files, add the probe before export. Import a matching log and TSV or use Launch + on a trusted, instrumented copy.",
                )
                if enabled
                else t(
                    "可导入已有日志，或在可信副本中点「普通启动」选择 PCK 旁的同名 EXE。",
                    "Import a log or use Launch to select the matching EXE beside a trusted copy of the PCK.",
                )
            )
            return
        self.runtime_hint.setText(
            t(
                "在可信副本接入探针后点击增强启动，或导入同一次运行的日志和 TSV 采样文件。",
                "Launch a trusted copy with the probe installed, or import a log and TSV from the same run.",
            )
            if enabled
            else t(
                "点顶部「试玩并分析」自动接入探针。勾选记录可调整合并结果和导出范围。",
                "Play & analyze prepares the probe automatically. Check runs to include them in the analysis and export.",
            )
        )

    def probe_help(self):
        t = self.t
        self.details(
            t("增强追踪 · 接入探针", "Enhanced tracing · Probe setup"),
            t(
                "源码工程可用「试玩并分析」自动接入。PCK 需在导出前接入探针。以下为手动模式。\n\n1. 准备可信的测试副本。在提灯目录查看 docs/enhanced.md，按说明接入 probes/ 中的探针。\n\n"
                "2. 扫描副本，勾选自备探针，点击增强启动。提灯为子进程单独设置个人目录。游戏仍可写入副本、其他固定路径或访问网络。\n\n"
                "3. 关闭游戏后，在证据筛选中选择缓存命中。双击资源查看每次测试的首次命中帧。\n\n"
                "已有采样时，勾选自备探针，依次导入同一局的详细日志和 TSV 文件。",
                "Play & analyze prepares a source project copy. For PCK files, add the probe before export. Manual setup follows.\n\n1. Prepare a trusted test copy. Follow docs/enhanced.md in the Lantern folder to integrate the probe from probes/.\n\n"
                "2. Scan the copy, check Own probe and click Launch +. Lantern redirects user directories for the child process. The game can still write to the copy or other fixed paths and access the network.\n\n"
                "3. Close the game. Filter by Cache hit and double-click a resource for the first hit frame in each run.\n\n"
                "For existing captures, enable Own probe and import the verbose log and TSV from the same run.",
            ),
        )

    def sampling_lines(self, run):
        t = self.t
        s = run.get("sampling")
        if not s:
            if run.get("enhanced"):
                return [
                    t(
                        "未收到有效采样，已保留运行日志。请核对探针设置。",
                        "Log only. Check probe setup for missing or invalid samples.",
                    )
                ]
            return []
        text = t("缓存命中 ", "Cache hits ") + str(len(run.get("cached", ())))
        if s.get("requests"):
            text += (
                t("   ·   请求覆盖 ", "   ·   Covered requests ")
                + f"{s['matched']}/{s['requests']} ({s['matched'] / s['requests']:.2%})"
            )
        lines = [text]
        if s.get("frames"):
            lines.append(
                t("帧 ", "Frames ")
                + f"{s['frames']:,}"
                + t("   ·   轮次 ", "   ·   Sweeps ")
                + str(s["rounds"])
            )
            if s.get("median_us") is not None and s.get("p95_us") is not None:
                lines.append(
                    t("查询耗时  中位 / P95   ", "Query median / P95   ")
                    + f"{s['median_us'] / 1000:.3f} / {s['p95_us'] / 1000:.3f} ms"
                )
        return lines

    def read_run(self):
        item = self.sessions.currentItem()
        t = self.t
        if not item:
            self.runinfo.setPlainText(
                t(
                    "还没有运行记录。可导入这个 PCK 对应的 Godot --verbose 日志。",
                    "No runs yet. Import a Godot --verbose log for this PCK.",
                )
                if self.packed
                else t(
                    "点击顶部「试玩并分析」，或导入 Godot --verbose 日志。",
                    "Click Play & analyze or import a Godot --verbose log.",
                )
            )
            return
        r = item.record
        details = []
        if r.get("historical"):
            details.append(self.tag("history") + f" × {len(r['history_seen'])}")
        elif r.get("automatic"):
            details.append(
                t("本次新增确认 ", "Newly confirmed ") + str(r.get("added", "—"))
            )
        self.runinfo.setPlainText(
            "\n".join(
                [
                    f"#{r['id']}   {r['name']}",
                    *details,
                    *([] if r.get("historical") else self.sampling_lines(r)),
                    *(
                        [t("采样目录 ", "Capture folder ") + "traces/" + r["capture"]]
                        if r.get("capture")
                        else []
                    ),
                    f"{r['start']}   →   {r['end']}",
                    *r["warnings"],
                ]
            )
        )

    def toggle_runs(self, all_rows):
        item = self.sessions.currentItem()
        if not item:
            return
        self.sessions.blockSignals(True)
        for i in range(self.sessions.topLevelItemCount()):
            child = self.sessions.topLevelItem(i)
            child.setCheckState(
                0, Qt.Checked if all_rows or child == item else Qt.Unchecked
            )
        self.sessions.blockSignals(False)
        self.select_runs()

    def select_runs(self):
        if self.busy:
            return
        self.unchecked = {
            self.sessions.topLevelItem(i).record["id"]
            for i in range(self.sessions.topLevelItemCount())
            if self.sessions.topLevelItem(i).checkState(0) != Qt.Checked
        }
        self.chosen = [
            self.sessions.topLevelItem(i).record
            for i in range(self.sessions.topLevelItemCount())
            if self.sessions.topLevelItem(i).checkState(0) == Qt.Checked
        ]
        self.data = service.analyze(self.raw, self.chosen)
        self.refresh_analysis()

    def duplicates(self):
        page, title = self.pages[4]
        t = self.t
        self.dupinfo = label(title, "", "note")
        label(
            page,
            t(
                "先按大小分组，再校验内容哈希。每组保留一个文件估算空间，实际引用可能各不相同。",
                "Equal sizes are checked by content hash. Savings assume one copy per group. References may differ.",
            ),
            "note",
            True,
        )
        self.dups = Grid(
            self,
            page,
            [
                (t("相对路径", "Path"), 310),
                (t("分组", "Group"), 98),
                (t("大小", "Size"), 123, size),
                (t("组内数量", "Copies"), 106),
                (t("引用源", "Sources"), 96),
                (t("内容哈希", "Hash"), 255),
            ],
        )

    def snapshots(self):
        page, title = self.pages[5]
        t = self.t
        self.compare = button(title, t("对比", "Compare"), self.diff, "diff")
        row = box(page, True)
        self.before = combo(row, stretch=1)
        label(row, " → ")
        self.after = combo(row, stretch=1)
        self.before.currentIndexChanged.connect(self.diff_reset)
        self.after.currentIndexChanged.connect(self.diff_reset)
        self.summary = label(page, "", "note", True)
        self.changes = Grid(
            self,
            page,
            [
                (t("相对路径", "Path"), 305),
                (t("变更类型", "Change"), 155),
                (t("分组 / 引用来源", "Group / Source"), 340),
            ],
        )

    def diff_reset(self):
        if self.busy:
            return
        self.changes.fill([])
        self.changes.filters({})
        self.summary.setText(
            self.t(
                "选择两个快照并点击对比。", "Select two snapshots, then click Compare."
            )
        )

    def diff(self):
        t = self.t
        a = self.before.currentData()
        b = self.after.currentData()
        if not a or not b or a == b:
            self.summary.setText(
                t("请选择两个不同的快照。", "Choose two distinct snapshots.")
            )
            return

        def compute(progress, cancel):
            before, after = self.db.get(a), self.db.get(b)
            result = core.diff(before, after)
            if self.packed:
                result["package_delta"] = after["package_size"] - before["package_size"]
            return result

        self.start(
            compute, t("正在对比", "Comparing"), self.diff_result, can_cancel=False
        )

    def diff_result(self, result):
        t = self.t
        val = result["size_delta"]
        sizes = "   ·   ".join(
            f"{self.kind(k)} {n:+d}" for k, n in result["counts_delta"].items()
        )
        outer_delta = result.get("package_delta", 0)
        self.summary.setText(
            (
                t("包体变化  ", "Pack delta  ")
                + ("+" if outer_delta > 0 else "")
                + size(outer_delta)
                + "   ·   "
                if self.packed
                else ""
            )
            + (
                t("包内条目变化  ", "Entry delta  ")
                if self.packed
                else t("源文件变化  ", "Source delta  ")
            )
            + ("+" if val > 0 else "")
            + size(val)
            + "    /    "
            + sizes
        )
        titles = {
            "added": t("新增", "Added"),
            "removed": t("移除", "Removed"),
            "changed": t("内容变化", "Changed"),
            "new_duplicates": t("新增重复", "New duplicate"),
            "new_missing": t("新增失效引用", "New broken link"),
        }
        rows = []
        for k, color in [("added", GREEN), ("removed", RED), ("changed", BLUE)]:
            rows.extend((p, titles[k], "—", [k], color) for p in result[k])
        k = "new_duplicates"
        for i, group in enumerate(result[k], 1):
            rows.extend((p, titles[k], f"#{i}", [k], GOLD) for p in group)
        k = "new_missing"
        rows.extend(
            (p, titles[k], ref, [k], RED)
            for p, refs in result[k].items()
            for ref in refs
        )
        self.changes.filters(titles)
        self.changes.fill(rows)

    def settings(self):
        t = self.t
        page, title = self.pages[6]
        button(
            title, t("保存设置", "Save settings"), self.save_settings, style="action"
        )
        body = scroll(page)
        label(body, t("工程测试用引擎", "Godot executable for projects"), "sub")
        row = box(body, True)
        self.engine = QLineEdit(self.db.setting("engine", ""))
        self.engine.setPlaceholderText("Godot_v4.7-stable_win64.exe")
        row.addWidget(self.engine, 1)
        button(row, t("浏览", "Browse"), self.engine_dialog, "folder")
        label(
            body,
            t(
                "工程请先用匹配版本的 Godot 导入素材。测试 PCK 时，另选同目录、同名的游戏 EXE。",
                "Import assets with a matching Godot version first. For a PCK, select the matching game EXE beside the pack at launch.",
            ),
            "note",
            True,
        )
        body.addSpacing(12)
        label(body, t("附加排除规则", "Additional scan exclusions"), "sub")
        self.exclusions = QPlainTextEdit()
        self.exclusions.setPlainText(self.db.setting("exclude", ""))
        self.exclusions.setPlaceholderText("addons/*\n*.bak")
        self.exclusions.setMinimumHeight(82)
        self.exclusions.setMaximumHeight(170)
        body.addWidget(self.exclusions)
        label(
            body,
            t(
                "每行一个文件名、目录名或相对路径，支持 * 和 ?。保存后对下次工程和发行包扫描生效。",
                "One file, folder or relative pattern per line. Supports * and ?. Applies to all projects and packs on the next scan.",
            ),
            "note",
            True,
        )
        body.addSpacing(12)
        self.anonymous = QCheckBox(
            t("导出时隐藏工程名和测试名", "Hide project and run names in exports")
        )
        self.anonymous.setChecked(self.db.setting("anonymous", "1") == "1")
        self.anonymous.toggled.connect(
            lambda value: self.db.set_setting("anonymous", str(int(value)))
        )
        body.addWidget(self.anonymous)
        label(body, t("本地数据", "Local storage"), "sub")
        label(body, str(self.db.home), "note", True).setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        label(
            body,
            t(
                "本地保存快照、记录和设置。报告保留资源相对路径，分享前请检查文件名。",
                "Snapshots, run summaries and settings stay here. Review relative asset paths before sharing exports.",
            ),
            "note",
            True,
        )
        body.addStretch()

    def save_settings(self):
        self.db.set_setting("engine", self.engine.text().strip().strip('"'))
        self.db.set_setting("exclude", self.exclusions.toPlainText())
        self.status.setText(self.t("  设置已保存", "  Settings saved"))

    def engine_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            self.t("选择 Godot 4", "Choose Godot 4"),
            "",
            "Godot (*.exe)",
        )
        if path:
            self.engine.setText(path)
        return path

    def project_engine(self, *, automatic):
        """Resolve a project editor before prompting for a name or launch approval."""
        engine = self.db.setting("engine", "")
        if not engine:
            if automatic:
                engine = service.find_engine()
            return engine or self.engine_dialog()
        try:
            launch.program(engine)
        except (OSError, ValueError):
            self.go(6)
            self.engine.setFocus()
            self.engine.selectAll()
            self.error(
                self.t(
                    "已保存的 Godot 路径不可用。请点「浏览」选择 Godot 4 程序，"
                    "再点「保存设置」后重试。",
                    "The saved Godot path is unavailable. Click Browse to select "
                    "the Godot 4 executable, then Save settings and try again.",
                )
            )
            return ""
        return engine

    def controls(self):
        idle = not self.job
        active = idle and self.data is not None
        self.projects.setEnabled(idle)
        self.choose.setEnabled(idle)
        self.demo.setEnabled(idle)
        self.openbtn.setEnabled(idle)
        for w in [
            self.scanbtn,
            self.testbtn,
            self.playbtn,
            self.outbtn,
            self.importbtn,
            self.enhanced,
            self.compare,
            self.after,
            self.before,
            self.sessions,
        ]:
            w.setEnabled(active)
        self.meter.setVisible(not idle)
        self.stop.setVisible(not idle and self.can_cancel)
        self.stop.setEnabled(True)
        self.nav[0].setText(
            "   " + (self.t(*NAV[0][1:]) if self.data else self.t("开始", "Start"))
        )
        for w in self.nav[1:6]:
            w.setEnabled(self.data is not None)

    def recent(self):
        self.projects.clear()
        if not self.root:
            self.projects.addItem(self.t("最近打开", "Recent"), "")
        for p in self.db.recent():
            text = self.data["name"] if p == self.root else Path(p).name
            self.projects.addItem(f"{text}   /   {p}", p)
            self.projects.setItemData(
                self.projects.count() - 1, _tip(p), Qt.ToolTipRole
            )
        self.projects.setCurrentIndex(self.projects.findData(self.root))
        self.projects.setToolTip(_tip(self.root))
        self.projects.view().setMinimumWidth(470)

    def dragEnterEvent(self, e):
        if not self.job and e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            url = e.mimeData().urls()[0]
            if url.isLocalFile() and not url.host():
                self.open_project(url.toLocalFile())
                e.acceptProposedAction()

    def open_file(self):
        if self.job:
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            self.t("打开工程或发行包", "Open project or pack"),
            self.root,
            "Godot (project.godot *.pck);;PCK (*.pck);;Godot Project (project.godot)",
        )
        if path:
            self.open_project(path)

    def scan(self):
        if self.root:
            self.open_project(self.root)

    def open_project(self, root):
        if self.job or not root:
            return
        self.recent()
        try:
            p = local_path(root)
            if p.name.lower() == "project.godot":
                launch.regular(p)
                p = p.parent
            if not (p.suffix.lower() == ".pck" and p.is_file()):
                launch.regular(p / "project.godot")
            root = service.project(p)
        except (OSError, ValueError):
            self.error(
                self.t(
                    "请选择本机的 project.godot、所在工程目录或 .pck 文件，避开链接。",
                    "Choose a local project.godot, project folder or .pck file without links.",
                )
            )
            return
        exclude = self.db.setting("exclude", "").splitlines()

        def scanned(raw):
            if self.root != root:
                self.unchecked.clear()
                self.enhanced.setChecked(False)
                for grid in (
                    self.top,
                    self.files,
                    self.dups,
                    self.observed,
                    self.changes,
                ):
                    grid.search.clear()
                    grid.filter.setCurrentIndex(0)
            self.root = root
            self.raw = raw
            self.update_pages()
            self.recent()
            self.go(0)
            self.status.setText(
                self.t(
                    "  已保存快照   /   复用文件  ", "  Snapshot saved   /   Reused  "
                )
                + str(raw["reused"])
            )

        self.start(
            lambda cb, cancel: self.db.scan(root, exclude, cb, cancel),
            self.t("正在扫描", "Scanning"),
            scanned,
        )

    def play_prompt(self, plan):
        t = self.t
        dialog = QDialog(self)
        dialog.setWindowTitle(t("试玩并分析", "Play & analyze"))
        dialog.resize(610, 435)
        layout = QVBoxLayout(dialog)
        layout.setSpacing(10)
        label(
            layout,
            t(
                "提灯将创建临时副本并自动接入探针",
                "Lantern will prepare a temporary copy and probe",
            ),
            "title",
            True,
        )
        paths = QPlainTextEdit()
        paths.setReadOnly(True)
        lines = [
            t("来源  ", "Source  ") + str(plan.root),
            t("目标  ", "Target  ") + str(plan.target),
            t("程序  ", "Program  ") + str(plan.engine),
        ]
        paths.setPlainText("\n".join(lines))
        paths.setMinimumHeight(78)
        layout.addWidget(paths)
        label(
            layout,
            t(
                "只运行可信来源，请预留磁盘空间。副本按当前用户权限运行，仍可联网、读写其他文件及云存档。提灯会重定向个人目录，保留测试档和采样。取消可继续静态查看。",
                "Allow disk space. Only run trusted files. The copy has your file and network access, including cloud saves. Lantern redirects user folders and keeps test profiles and traces. Cancel to keep browsing.",
            ),
            "note",
            True,
        )
        label(
            layout,
            t(
                "预导入可能执行插件。Godot 4.5 还会在临时副本中记录 GDScript 同步加载的返回结果。",
                "Import may run plugins. On Godot 4.5 the temporary copy also records synchronous GDScript load results.",
            ),
            "note",
            True,
        )
        name = QLineEdit()
        default = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        name.setPlaceholderText(
            t("测试名称（可选）  ", "Run name (optional)  ") + default
        )
        layout.addWidget(name)
        controls = box(layout, True)
        controls.addStretch()
        cancel = button(controls, t("取消", "Cancel"), dialog.reject)
        cancel.setDefault(True)
        accept = button(
            controls,
            t("创建副本并启动", "Prepare & launch"),
            dialog.accept,
            "play",
            "action",
        )
        accept.setAutoDefault(False)
        cancel.setFocus()
        return (
            (name.text().strip() or default)
            if dialog.exec() == QDialog.Accepted
            else None
        )

    def play(self):
        if self.job or not self.data:
            return
        t = self.t
        if self.packed:
            self.go(3)
            return
        if not service.auto_kind(self.root):
            self.error(
                t("缺少 project.godot，请重新打开工程。", "Reopen a project containing project.godot.")
            )
            return
        engine = self.project_engine(automatic=True)
        if not engine:
            return
        try:
            plan = launch.review(
                self.db.home, self.root, self.raw, engine, automatic=True
            )
        except (OSError, ValueError) as err:
            self.error(str(err))
            return
        engine = str(plan.engine)
        name = self.play_prompt(plan)
        if name is None:
            return
        self.db.set_setting("engine", engine)
        self.engine.setText(engine)
        self.go(3)

        def completed(run):
            self.update_pages()
            self.status.setText(
                t("  本次新增确认 ", "  Newly confirmed ")
                + str(run.get("added", 0))
                + "   ·   "
                + self.reviewbtn.text()
            )

        self.start(
            lambda cb, cancel: self.db.trace(
                self.root,
                self.raw,
                name,
                engine,
                "",
                cancel,
                automatic=True,
                approval=plan,
                progress=cb,
            ),
            t(
                "准备试玩副本，退出游戏后自动分析",
                "Preparing a copy. Close the game to analyze",
            ),
            completed,
            launching=True,
        )

    def launch(self, importing=False):
        if self.job or not self.data:
            return
        t = self.t
        engine = ""
        log = ""
        options = {"enhanced": True} if self.enhanced.isChecked() else {}
        if importing:
            log, _ = QFileDialog.getOpenFileName(
                self,
                t("导入运行日志", "Import run log"),
                "",
                "Godot (*.log *.txt);;All (*)",
            )
            if not log:
                return
            if options:
                cache_log, _ = QFileDialog.getOpenFileName(
                    self,
                    t(
                        "选择同一次运行的缓存采样",
                        "Select the cache sample from this run",
                    ),
                    str(Path(log).with_suffix(".tsv")),
                    "TSV (*.tsv)",
                )
                if not cache_log:
                    return
                options["cache_log"] = cache_log
        elif self.packed:
            expected = Path(self.root).with_suffix(".exe")
            try:
                launch.program(expected)
            except (OSError, ValueError):
                self.error(
                    t(
                        "发行包旁缺少同名游戏程序，可在运行追踪页导入日志。",
                        "No matching game EXE beside this pack. Import a log in Runtime instead.",
                    )
                )
                return
            engine, _ = QFileDialog.getOpenFileName(
                self,
                t("选择同名游戏程序", "Choose the matching game executable"),
                str(expected),
                "Game (*.exe)",
            )
            if not engine:
                return
            if Path(engine) != expected:
                self.error(
                    t(
                        "请选择发行包旁的同名 EXE。",
                        "Choose the same-name EXE next to this pack.",
                    )
                )
                return
        else:
            engine = self.project_engine(automatic=False)
            if not engine:
                return
        name, ok = QInputDialog.getText(
            self,
            t("运行追踪", "Runtime"),
            t("测试名称", "Test name"),
            text=t("导入记录 ", "Import ")
            + datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if log
            else datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
        if not ok:
            return
        if not importing:
            try:
                plan = launch.review(
                    self.db.home, self.root, self.raw, engine, **options
                )
            except (OSError, ValueError) as err:
                self.error(str(err))
                return
            engine = str(plan.engine)
            msg = QMessageBox(self)
            msg.setIcon(QMessageBox.Warning)
            msg.setWindowTitle(t("确认启动测试", "Confirm launch"))
            msg.setTextFormat(Qt.PlainText)
            msg.setText(
                (
                    t(
                        "将直接启动自备探针的副本，重定向个人目录并记录日志和采样。",
                        "Run this copy with your existing probe, redirect user folders, and collect logs and samples.",
                    )
                    if options
                    else t(
                        "将直接启动同名游戏程序并记录详细日志。建议使用可信的测试副本。",
                        "Run the matching game EXE with verbose logging. Choose a trusted test copy.",
                    )
                    if self.packed
                    else t(
                        "Godot 将直接运行所选工程和插件并记录详细日志。",
                        "Godot will run this project and its plugins with verbose logging.",
                    )
                )
                + t(
                    "\n程序拥有当前用户的文件和网络权限，可能改写缓存、本机或云存档。取消可继续静态查看。",
                    "\nThis uses your file and network permissions and may change caches, local saves or cloud saves. Cancel to keep browsing.",
                )
                + f"\n\n{plan.target}\n{plan.engine}"
            )
            yes = msg.addButton(t("启动测试", "Launch"), QMessageBox.AcceptRole)
            no = msg.addButton(t("取消", "Cancel"), QMessageBox.RejectRole)
            msg.setDefaultButton(no)
            msg.setEscapeButton(no)
            no.setFocus()
            msg.exec()
            if msg.clickedButton() != yes:
                return
            options["approval"] = plan
            if not self.packed:
                self.db.set_setting("engine", engine)
        self.go(3)

        def completed(run):
            self.update_pages()
            self.status.setText(
                "  #"
                + str(run["id"])
                + "   "
                + run["name"][:35]
                + "   /   "
                + self.tag("loaded")
                + f" {len(run['seen'])}"
                + t("   ·   仅尝试 ", "   ·   Attempts only ")
                + str(len(requests(run)))
            )

        state = (
            t("导入中", "Importing")
            if importing
            else t("追踪中，关闭游戏后完成采集", "Tracing. Close the game to finish")
        )
        self.start(
            lambda cb, cancel: self.db.trace(
                self.root, self.raw, name, engine, log, cancel, **options
            ),
            state,
            completed,
            launching=not importing,
        )

    def export(self):
        t = self.t
        path, selected = QFileDialog.getSaveFileName(
            self,
            t("导出报告", "Export report"),
            "Lantern-" + datetime.now().strftime("%Y%m%d-%H%M%S"),
            "HTML (*.html);;CSV (*.csv);;JSON (*.json)",
            "",
            QFileDialog.DontConfirmOverwrite,
        )
        if not path:
            return
        dest = Path(path)
        if dest.suffix.lower() not in {".html", ".csv", ".json"}:
            dest = Path(path + "." + selected.split("*.")[1].rstrip(")"))
        try:
            dest = local_path(dest, missing=True)
            overwrite = dest.exists()
        except (OSError, ValueError) as err:
            self.error(str(err))
            return
        if overwrite:
            msg = QMessageBox(self)
            msg.setTextFormat(Qt.PlainText)
            msg.setWindowTitle(t("覆盖文件？", "Overwrite?"))
            msg.setText(str(dest))
            msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            msg.setDefaultButton(QMessageBox.No)
            if msg.exec() != QMessageBox.Yes:
                return
        data = self.data
        if self.sessions.topLevelItemCount() and not self.chosen:
            data = dict(data, runs_unselected=True)
        anonymous = self.anonymous.isChecked()

        def done(_):
            self.status.setText(t("  导出成功   /   ", "  Exported   /   ") + str(dest))
            self.status.setToolTip(_tip(dest))

        self.start(
            lambda cb, cancel: (
                service.export(data, dest, anonymous=anonymous, overwrite=overwrite)
                or True
            ),
            t("导出中", "Exporting"),
            done,
            can_cancel=False,
        )

    def start(self, fn, state, done, can_cancel=True, launching=False):
        if self.job:
            return
        self.can_cancel = can_cancel
        self.launching = launching
        self.job = job = Job(fn)
        self.status.setText("  " + state + " …")
        self.stop.setText(
            self.t("停止游戏", "Stop game") if launching else self.t("取消", "Cancel")
        )
        self.meter.setRange(0, 0)
        self.controls()
        self.state = state
        self.done = done
        job.progress.connect(self.progress)
        job.finished.connect(self.finish)
        job.start()

    def progress(self, n, total):
        self.meter.setRange(0, total)
        self.meter.setValue(n)
        if not total and self.launching:
            self.status.setText(
                self.t(
                    "  正在准备探针和游戏，退出后自动分析",
                    "  Preparing probe and game. Analysis follows on exit.",
                )
            )
        else:
            self.status.setText(f"  {self.state}   /   {n:,}  ·  {total:,}")

    def finish(self):
        job = self.job
        job.wait()
        self.job = None
        try:
            if job.error:
                self.error(job.error)
            elif job.result is None:
                self.status.setText(self.t("  已取消", "  Cancelled"))
            else:
                self.status.setText(self.t("  已完成", "  Done"))
                self.done(job.result)
        except Exception as e:  # noqa: BLE001 - surface worker failures in the GUI
            self.error(str(e))
        finally:
            self.done = None
            self.controls()
            job.deleteLater()

    def error(self, s):
        self.status.setText(self.t("  操作失败", "  Operation failed"))
        m = QMessageBox(self)
        m.setIcon(QMessageBox.Warning)
        m.setTextFormat(Qt.PlainText)
        m.setText(clean(str(s)))
        m.exec()

    def cancel(self):
        if not self.job or not self.can_cancel:
            return
        if (
            self.launching
            and QMessageBox.question(
                self,
                self.t("结束游戏", "Stop game"),
                self.t(
                    "强制结束会丢失未保存的游戏进度，日志可能不完整。继续吗？",
                    "Force stop? Unsaved progress may be lost and logs may be incomplete.",
                ),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        if self.job:
            self.job.requestInterruption()
            self.stop.setEnabled(False)

    def closeEvent(self, e):
        if self.job:
            self.status.setText(
                self.t(
                    "  请先等待当前任务完成或取消任务",
                    "  Finish or cancel the current job first",
                )
            )
            e.ignore()
        else:
            e.accept()

    def update_pages(self):
        self.busy = True
        self.trace_mode(self.enhanced.isChecked())
        all_runs = [service.current_run(self.raw, r) for r in self.db.runs(self.root)]
        self.unchecked.intersection_update(r["id"] for r in all_runs)
        self.chosen = [r for r in all_runs if r["id"] not in self.unchecked]
        self.broken = {}
        for target, sources in self.raw["missing"].items():
            for source in sources:
                self.broken.setdefault(source, []).append(target)
        self.data = service.analyze(self.raw, self.chosen)
        t = self.t
        self.aliases_by_entry = {}
        if self.packed:
            for logical, physical in self.raw.get("aliases", {}).items():
                if logical != physical:
                    self.aliases_by_entry.setdefault(physical, []).append(logical)
        filters = {k: self.tag(k) for k in TAGS}
        filters["cached"] = t("缓存命中", "Cache hit")
        filters["cycle"] = t("循环引用", "Cycle")
        if self.raw.get("entry_known", not self.packed):
            filters["reachable"] = t("入口可达", "Reachable")
        self.files.filters(filters)
        self.files.table.setColumnHidden(7, self.packed)
        self.total_caption.setText(
            t("包内条目总量", "Entry size")
            if self.packed
            else t("源文件总量", "Source size")
        )
        self.sessions.clear()
        for run in all_runs:
            item = QTreeWidgetItem(
                [
                    f"#{run['id']}  "
                    + (t("历史 · ", "History · ") if run.get("historical") else "")
                    + run["name"],
                    "—" if run.get("historical") else str(len(run["seen"])),
                    "—" if run.get("historical") else str(len(requests(run))),
                ]
            )
            item.record = run
            item.setToolTip(0, _tip(run["name"]))
            item.setCheckState(
                0, Qt.Unchecked if run["id"] in self.unchecked else Qt.Checked
            )
            if run["warnings"]:
                item.setForeground(0, QColor(GOLD))
            self.sessions.addTopLevelItem(item)
        if all_runs:
            index = next(
                (i for i, r in enumerate(all_runs) if r["id"] not in self.unchecked), 0
            )
            self.sessions.setCurrentItem(self.sessions.topLevelItem(index))
        self.read_run()
        for c in (self.before, self.after):
            c.clear()
        for key, d in self.db.history(self.root):
            for c in (self.before, self.after):
                c.addItem(f"#{key}   {d[:19].replace('T', ' ')}", key)
        self.before.setCurrentIndex(min(1, self.before.count() - 1))
        entries = self.raw["files"]
        self.target.clear()
        self.target.addItems(list(entries) + list(self.raw["missing"]))
        if self.packed:
            # Show an inspectable branch even when project.binary hides the entry point.
            first = next(
                (p for p, f in entries.items() if f["kind"] == "Scene" and f["deps"]),
                next(iter(entries), ""),
            )
            self.target.setCurrentText(first)
        else:
            self.target.setCurrentText("project.godot")
        self.kind_filter.clear()
        self.kind_filter.addItem(self.t("全部分类", "All kinds"), "")
        for k in self.data["stats"]["kinds"]:
            self.kind_filter.addItem(self.kind(k), k)
        self.busy = False
        self.diff_reset()
        if self.before.count() < 2:
            self.summary.setText(
                self.t(
                    "重新扫描后可对比任意两个快照。",
                    "Rescan to compare any two snapshots.",
                )
            )
        self.graph()
        self.refresh_analysis()

    def refresh_analysis(self):
        d = self.data
        stats = d["stats"]
        files = d["files"]
        t = self.t
        labels = {k: self.tag(k) for k in TAGS}
        rows = {}
        groups = Counter(f["duplicate"] for f in files.values() if f["duplicate"])
        numbers = {g: f"#{i:03d}" for i, g in enumerate(groups, 1)}
        dupe = []
        counts = Counter()
        for p, f in files.items():
            tags = f["tags"]
            counts.update(tags)
            status = " · ".join(labels[k] for k in tags)
            accent = TAGS[tags[0]][2] if tags else DIM
            keys = (
                tags
                + (["cached"] if f.get("cached") else [])
                + (["cycle"] if f["cycle"] else [])
                + (["reachable"] if f["reachable"] else [])
            )
            rows[p] = (
                p,
                f["size"],
                status,
                self.kind(f["kind"]),
                len(f["refs"]),
                len(f["deps"]),
                t("是", "Yes") if f["latest"] else "—",
                0 if self.packed else f["mtime"],
                f["uid"],
                " · ".join(f["errors"]),
                keys,
                accent,
            )
            if g := f["duplicate"]:
                dupe.append(
                    (p, numbers[g], f["size"], groups[g], len(f["refs"]), g, [g], GOLD)
                )
        self.top.fill(
            [
                (p, rows[p][3], rows[p][1], rows[p][2], [files[p]["kind"]], rows[p][-1])
                for p in stats["top"]
            ]
        )
        for p, sources in d["missing"].items():
            rows[p] = (
                p,
                0,
                self.tag("missing"),
                "—",
                len(sources),
                0,
                "—",
                0,
                "",
                " · ".join(sources),
                ["missing"],
                RED,
            )
        self.reviewbtn.setText(t("查看待检查 ", "Review ") + f"{counts['review']:,}")
        self.resource_rows = list(rows.values())
        self.filter_kind()
        group_unit = t("组", "group" if len(groups) == 1 else "groups")
        self.dupinfo.setText(
            f"{len(groups)} "
            + group_unit
            + "   /   "
            + t("可节省 ", "Potential ")
            + size(stats["saved"])
        )
        self.dups.filters(numbers)
        self.dups.fill(sorted(dupe, key=lambda r: r[1]))
        self.info.setText(
            (f"PCK v{d['pack_version']}    /    " if self.packed else "")
            + "Godot "
            + d["version"]
            + "    /    "
            + d.get("created", "")[:19].replace("T", " ")
        )
        unit = t("个条目", "entries") if self.packed else t("个文件", "files")
        nums = [
            (
                size(stats["size"]),
                f"{len(files):,} " + unit,
            ),
            (
                f"{stats['observed'] / max(len(files), 1):.1%}",
                f"{stats['observed']:,} / {len(files):,}",
            ),
            (size(stats["review"]), f"{counts['review']:,} " + unit),
            (size(stats["saved"]), f"{len(groups):,} " + t("组重复", group_unit)),
        ]
        if not self.chosen:
            hint = (
                t("未勾选记录", "No runs selected")
                if self.sessions.topLevelItemCount()
                else t("暂无运行记录", "No runs yet")
            )
            nums[1] = ("—", hint)
        elif all(r.get("historical") for r in self.chosen):
            nums[1] = ("—", t("仅有历史记录，请复测", "History only · retest"))
        for (value, desc), (n, m) in zip(self.metrics, nums):
            value.setText(n)
            desc.setText(m)
        while self.usage.count():
            self.usage.takeAt(0).widget().deleteLater()
        bars = box(self.usage, True, g=3)
        legend = box(self.usage, True, g=10)
        colors = [
            BLUE,
            GREEN,
            GOLD,
            "#c399ee",
            "#ef907c",
            "#66cbd5",
            "#f6a2cb",
            "#b4c477",
            "#9b9ddc",
            DIM,
        ]
        for i, (k, vals) in enumerate(
            sorted(stats["kinds"].items(), key=lambda x: -x[1]["size"])
        ):
            if i % 3 == 0 and i:
                legend = box(self.usage, True, g=10)
            shade = colors[i % len(colors)]
            bar = QFrame()
            bar.setStyleSheet(f"background:{shade}; border-radius:2px")
            bar.setFixedHeight(9)
            bars.addWidget(
                bar, max(1, int(vals["size"] * 1000 / max(1, stats["size"])))
            )
            txt = f"{self.kind(k)}  {vals['count']:,}   /   {size(vals['size'])}"
            caption = label(legend, txt, "note", True)
            caption.setStyleSheet(f"color:{shade}")
            legend.setStretchFactor(caption, 1)
            bar.setToolTip(_tip(txt))
        if len(stats["kinds"]) % 3:
            legend.addStretch(3 - len(stats["kinds"]) % 3)
        if self.packed:
            summary = (
                t("发行包  ", "PCK file  ")
                + size(d["package_size"])
                + f" ({d['package_size']:,} B)"
            )
            summary += (
                t("    ·    索引 ", "    ·    Indexed ")
                + f"{d.get('index_count', len(files)):,}"
            )
            if not d.get("entry_known", False):
                summary += t("    ·    入口未知", "    ·    Entry point unknown")
        else:
            summary = (
                t("导入缓存  ", "Import cache  ")
                + size(d["cache_size"])
                + t("    ·    导出包未测量", "    ·    Export size unknown")
            )
        self.cache.setText(
            summary
            + t("    ·    已合并 ", "    ·    Runs merged  ")
            + str(len(self.chosen))
        )
        self.alert.setVisible(bool(d["warnings"] or d["missing"] or counts["limited"]))
        self.alert.setText(
            f"{self.tag('missing')}  {len(d['missing'])}     /     {self.tag('limited')}  {counts['limited']}     /     "
            + t("扫描提示", "Scan warnings")
            + f"  {len(d['warnings'])}    ›"
        )
        obs = {}
        for r in self.chosen:
            for p in r.get("history_seen", ()):
                ids, keys = obs.setdefault(p, ([], set()))
                keys.add("history")
                ids.append(f"#{r['id']}" + t("(历史)", "(past)"))
            seen, failed = set(r["seen"]), set(r.get("failed", []))
            resident = set(r.get("resident", ()))
            cached = set(r.get("cached", ()))
            for p in r.get("unmatched", ()):
                ids, keys = obs.setdefault(p, ([], set()))
                keys.add("unmatched")
                ids.append(f"#{r['id']}")
            for p in requests(r) | seen | failed:
                ids, keys = obs.setdefault(p, ([], set()))
                status = (
                    "failed" if p in failed else "loaded" if p in seen else "attempt"
                )
                keys.add(status)
                if p in seen:
                    keys.add("loaded")
                if p in resident:
                    keys.add("resident")
                if p in cached:
                    keys.add("cached")
                suffix = {"failed": "!", "attempt": "?", "loaded": ""}[status]
                ids.append(f"#{r['id']}{suffix}")
        evidence = {
            "history": self.tag("history"),
            "unmatched": t("未映射路径", "Unmapped paths"),
            "cached": t("缓存命中", "Cache hit"),
            "loaded": self.tag("loaded"),
            "resident": t("退出时驻留", "Resident at exit"),
            "attempt": t("仅尝试", "Attempt only"),
            "failed": t("加载失败", "Load failed"),
        }
        self.observed.fill(
            [
                (
                    p,
                    "  ".join(ids),
                    " · ".join(label for key, label in evidence.items() if key in keys),
                    sorted(keys),
                    RED if "failed" in keys else GREEN if "loaded" in keys else GOLD,
                )
                for p, (ids, keys) in sorted(obs.items())
            ]
        )
        if self.chosen and all(r.get("historical") for r in self.chosen):
            self.merged.setText(t("仅有历史记录，请在当前版本复测。", "History only. Retest this version."))
            return
        self.merged.setText(
            t("合并记录 ", "Merged ")
            + str(len(self.chosen))
            + "   /   "
            + self.tag("loaded")
            + " "
            + str(stats["observed"])
            + (
                t("   ·   缓存命中 ", "   ·   Cache hits ")
                + str(sum("cached" in keys for _, keys in obs.values()))
                if any(r.get("sampling") for r in self.chosen)
                else ""
            )
            + t("   ·   ? 仅尝试 ", "   ·   ? Attempt only ")
            + str(stats.get("attempted", 0))
            + t("    ! 加载失败 ", "    ! Load failed ")
            + str(stats.get("failed", 0))
        )

    def warning_details(self):
        if self.data["warnings"]:
            self.details(
                self.t("扫描提示", "Scan warnings"), "\n".join(self.data["warnings"])
            )
        self.go(1)
        self.kind_filter.setCurrentIndex(0)
        self.files.search.clear()
        self.files.filter.setCurrentIndex(
            self.files.filter.findData("missing" if self.data["missing"] else "limited")
        )

    def details(self, title, text):
        from PySide6.QtWidgets import QDialog

        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(620, 390)
        layout = QVBoxLayout(dlg)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(text)
        layout.addWidget(view)
        button(layout, self.t("关闭", "Close"), dlg.accept)
        dlg.exec()

    def inspect_selected(self, grid):
        paths = grid.paths()
        if paths:
            self.inspect(paths[0])
        else:
            self.status.setText(self.t("  请先选择资源", "  Select a resource first"))

    def inspect(self, p):
        t = self.t
        d = self.data
        f = d["files"].get(p)
        lines = ["res://" + p, ""]
        if f:
            lines.extend(
                [
                    self.kind(f["kind"])
                    + "   /   "
                    + size(f["size"])
                    + ("" if self.packed else "   /   " + stamp(f["mtime"])),
                    *(
                        t("逻辑路径    ", "Logical path    ") + alias
                        for alias in self.aliases_by_entry.get(p, ())
                    ),
                    " · ".join(self.tag(k) for k in f["tags"]),
                    self.review_reason(f),
                    *(
                        self.tag("potential") + f"    {source}:{line}"
                        for source, line in f.get("potential", ())
                    ),
                    *(
                        self.tag("potential") + f"    {p}:{line} → " + ", ".join(paths)
                        for line, paths in f.get("possible_loads", ())
                    ),
                    t("依赖解析    ", "Dependency analysis    ")
                    + (
                        t("受限", "Limited")
                        if f["errors"]
                        else t("常规扫描", "Standard scan")
                    ),
                    "UID    " + (f["uid"] or "—"),
                    t("内容哈希    ", "Hash    ") + f["hash"],
                    t("入口可达", "Reachable")
                    if f["reachable"] and self.raw.get("entry_known", not self.packed)
                    else t("入口未到达", "Unreachable from entry")
                    if f.get("review_reason") == "unreachable"
                    else t("入口可达性未知", "Reachability unknown"),
                    t("循环引用", "Cycle") if f["cycle"] else "",
                    *f["errors"],
                    "",
                    t("观察记录", "Observed in"),
                ]
            )
            for run in self.chosen:
                for field, tag in (
                    ("runs", "loaded"),
                    ("history", "history"),
                    ("attempts", "attempt"),
                    ("failed", "failed"),
                ):
                    if run["id"] in f.get(field, ()):
                        source = (
                            t("退出时驻留", "Resident at exit")
                            if field == "runs" and run["id"] in f.get("resident", ())
                            else self.tag(tag)
                        )
                        if field == "runs" and run["id"] in f.get("cached", ()):
                            source += t("   ·   缓存命中", "   ·   Cache hit")
                            frame = run.get("first_frame", {}).get(p)
                            if frame is not None:
                                source += t(
                                    "   ·   首次命中帧 ", "   ·   First hit frame "
                                ) + str(frame)
                        lines.append(f"#{run['id']}   {run['name']}   ·   {source}")
            lines.extend(["", t("直接依赖", "Dependencies"), *f["deps"]])
            if self.broken.get(p):
                lines.extend(["", self.tag("missing"), *self.broken[p]])
        else:
            lines.append(t("当前扫描未找到文件", "Absent from the current scan"))
        lines.extend(
            [
                "",
                t("引用来源", "Referenced by"),
                *(f["refs"] if f else d["missing"].get(p, [])),
            ]
        )
        self.details(t("资源详情", "Resource details"), "\n".join(lines))

    def copy_paths(self, paths):
        QApplication.clipboard().setText("\n".join("res://" + p for p in paths))

    def open_folder(self, resource):
        try:
            root = local_path(self.root)
            folder = (
                root.parent
                if self.packed
                else local_path(root / resource, root=root).parent
            )
            if not folder.is_dir():
                raise ValueError(self.t("目录已变化", "Directory changed"))
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        except (OSError, ValueError) as err:
            self.error(str(err))

    def context(self, w, pos, paths):
        if not paths:
            return
        t = self.t
        menu = QMenu(self)
        p = paths[0]
        menu.addAction(t("查看详情", "Details"), lambda: self.inspect(p))
        menu.addAction(
            t("复制资源路径", "Copy resource paths"), lambda: self.copy_paths(paths)
        )
        if p in self.data["files"]:
            menu.addAction(
                t("打开发行包目录", "Open pack folder")
                if self.packed
                else t("打开所在目录", "Open folder"),
                lambda: self.open_folder(p),
            )

        def jump(i):
            self.go(2)
            self.target.setCurrentText(p)
            self.direction.setCurrentIndex(i)
            self.graph()

        if p in self.data["files"] or p in self.data["missing"]:
            menu.addSeparator()
            menu.addAction(t("查看依赖资源", "View dependencies"), lambda: jump(0))
            menu.addAction(t("查看引用来源", "View sources"), lambda: jump(1))
        menu.exec(w.viewport().mapToGlobal(pos))
        menu.deleteLater()
