"""PyQt5 toolbox: every tool as an icon, grouped by category, like a game center."""

from __future__ import annotations

import json
import signal
import sys
from pathlib import Path

try:
    from PyQt5.QtCore import QPointF, QProcess, QRectF, Qt, QTimer, QUrl, pyqtSignal
    from PyQt5.QtGui import QColor, QIcon, QDesktopServices, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
    from PyQt5.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                                 QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)
except ImportError as exc:  # Keep the failure useful when PyQt5 is missing.
    raise SystemExit("PyQt5 is required. Install it with: python -m pip install -r requirements.txt") from exc

import toolbox_catalog as catalog
from toolbox_core import command_for_tool, platform_folder

BASE_DIR = Path(__file__).resolve().parent
SEEN_FILE = Path.home() / ".config/small_toolbox/seen.json"

COLORS = {"Audio": ("#8b5cf6", "#ec4899"), "Video": ("#f43f5e", "#f97316"), "English": ("#3b82f6", "#06b6d4"),
          "Japanese": ("#e11d48", "#fb7185"), "Document": ("#f59e0b", "#eab308"), "Card": ("#14b8a6", "#84cc16"),
          "Telegram": ("#0ea5e9", "#38bdf8"), "System": ("#10b981", "#06b6d4")}
ORDER = list(COLORS)

# Icon drawings on a 48x48 grid: M/L/Q/C/Z path commands, O = circle (cx cy r).
GLYPHS = {
    "sliders": "M10 14L38 14M10 24L38 24M10 34L38 34M18 10L18 18M30 20L30 28M22 30L22 38",
    "convert": "M10 18L36 18L29 11M38 30L12 30L19 37",
    "tags": "M10 10L24 10L40 26L26 40L10 24Z O 18 18 2",
    "play": "M16 10L38 24L16 38Z",
    "phone": "M15 6L33 6L33 42L15 42Z M22 37L26 37",
    "speed": "M9 35C2 22 10 8 24 8C38 8 46 22 39 35M24 31L33 19",
    "tab": "M8 14L40 14M8 21L40 21M8 28L40 28M8 35L40 35M18 14L18 35M31 21L31 35",
    "guitar": "M30 8L40 18M34 14L24 24M24 24C18 20 8 24 8 32C8 40 18 42 22 38C26 36 24 32 28 30C30 27 26 25 24 24Z",
    "speak": "M9 20L16 20L26 11L26 37L16 28L9 28Z M32 18Q37 24 32 30M36 13Q45 24 36 35",
    "book": "M24 12C18 8 12 8 7 10L7 38C12 36 18 36 24 40C30 36 36 36 41 38L41 10C36 8 30 8 24 12ZM24 12L24 40",
    "insert": "M10 8L30 8L38 16L38 40L10 40Z M24 20L24 34M17 27L31 27",
    "cube": "M24 6L40 15L40 33L24 42L8 33L8 15Z M8 15L24 24L40 15M24 24L24 42",
    "film": "M8 10L40 10L40 38L8 38Z M16 10L16 38M32 10L32 38M8 19L16 19M8 29L16 29M32 19L40 19M32 29L40 29",
    "quiz": "M10 8L38 8L38 40L10 40Z M17 17L31 17M17 24L31 24M17 31L25 31",
    "sheet": "M9 9L39 9L39 39L9 39Z M9 19L39 19M19 19L19 39M24 29L28 33L35 25",
    "card": "O 24 24 18 O 24 24 10 O 24 24 2",
    "send": "M7 23L41 9L33 39L23 29Z M23 29L41 9",
    "leaf": "M27 5L13 27L23 27L20 43L36 20L26 20Z",
}


def colors_for(category: str) -> tuple[str, str]:
    """Known categories have fixed colours; a new one gets its own stable hue."""
    if category in COLORS:
        return COLORS[category]
    hue = sum(map(ord, category)) * 47 % 360
    return QColor.fromHsv(hue, 190, 230).name(), QColor.fromHsv((hue + 40) % 360, 200, 240).name()


def glyph_path(spec: str) -> QPainterPath:
    path, tokens = QPainterPath(), []
    for part in spec.replace("Z", " Z ").split():
        if part[0].isalpha():
            tokens.append(part[0])
            part = part[1:]
        while part:
            cut = next((i for i, ch in enumerate(part) if ch.isalpha()), len(part))
            if cut:
                tokens.append(float(part[:cut]))
            if cut < len(part):
                tokens.append(part[cut])
            part = part[cut + 1:]
    i = 0
    while i < len(tokens):
        command = tokens[i]
        i += 1
        need = {"M": 2, "L": 2, "Q": 4, "C": 6, "O": 3, "Z": 0}[command]
        n = tokens[i:i + need]
        i += need
        if command == "M":
            path.moveTo(*n)
        elif command == "L":
            path.lineTo(*n)
        elif command == "Q":
            path.quadTo(*n)
        elif command == "C":
            path.cubicTo(*n)
        elif command == "O":
            path.addEllipse(QPointF(n[0], n[1]), n[2], n[2])
        else:
            path.closeSubpath()
    return path


def font(size: int, bold: bool = False) -> QFont:
    f = QFont()
    f.setPixelSize(size)
    f.setBold(bold)
    return f


def paint_icon(p: QPainter, r: QRectF, tool, picture: QPixmap | None, running=False, new=False) -> None:
    ready = tool.state in (catalog.READY, catalog.SETUP)  # built tools keep their colour
    radius = r.width() * 0.24
    gradient = QLinearGradient(r.topLeft(), r.bottomRight())
    for stop, color in enumerate(colors_for(tool.category)):
        gradient.setColorAt(stop, QColor(color))
    p.save()
    if ready:
        p.setPen(Qt.NoPen)
        p.setBrush(gradient)
    else:
        p.setPen(QPen(QColor("#4b587a"), 1.5, Qt.DashLine))
        p.setBrush(QColor("#1c2438"))
    p.drawRoundedRect(r, radius, radius)
    ink = QColor("#ffffff" if ready else "#7d89a8")
    if picture and not picture.isNull():
        clip = QPainterPath()
        clip.addRoundedRect(r, radius, radius)
        p.setClipPath(clip)
        p.setOpacity(1.0 if ready else 0.4)
        p.drawPixmap(r.toRect(), picture)
        p.setClipping(False)
        p.setOpacity(1.0)
    elif tool.glyph in GLYPHS:
        p.translate(r.x() + r.width() * 0.19, r.y() + r.height() * 0.19)
        p.scale(r.width() * 0.62 / 48, r.width() * 0.62 / 48)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ink, 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(glyph_path(GLYPHS[tool.glyph]))
    else:  # no picture anywhere: initials
        words = "".join(c for c in tool.title if c.isupper())[:2] or tool.title[:2].upper()
        p.setFont(font(int(r.width() * 0.36), True))
        p.setPen(ink)
        p.drawText(r, Qt.AlignCenter, words)
    p.restore()
    p.save()
    if running:
        p.setPen(QPen(QColor("#0d1222"), 3))
        p.setBrush(QColor("#22c55e"))
        p.drawEllipse(QPointF(r.right() - 6, r.top() + 6), 9, 9)
    if tool.state != catalog.READY:  # corner badge: how to get it
        c = QPointF(r.right() - 8, r.bottom() - 8)
        p.setPen(QPen(QColor("#0d1222"), 3))
        p.setBrush(QColor({"setup": "#f59e0b", "install": "#3b82f6", "source": "#64748b"}[tool.state]))
        p.drawEllipse(c, 12, 12)
        p.setPen(QPen(QColor("#ffffff"), 2))
        if tool.state == catalog.SOURCE:
            p.setFont(font(11, True))
            p.drawText(QRectF(c.x() - 12, c.y() - 12, 24, 24), Qt.AlignCenter, "</>")
        else:
            p.drawLine(c + QPointF(0, -5), c + QPointF(0, 5))
            p.drawLine(c + QPointF(-4, 1), c + QPointF(0, 5))
            p.drawLine(c + QPointF(4, 1), c + QPointF(0, 5))
    if new:
        badge = QRectF(r.right() - 30, r.top() - 9, 42, 19)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#f43f5e"))
        p.drawRoundedRect(badge, 9, 9)
        p.setPen(QColor("#ffffff"))
        p.setFont(font(11, True))
        p.drawText(badge, Qt.AlignCenter, "NEW")
    p.restore()


class Grid(QWidget):
    """All sections and icons, painted on one widget that reflows with the width."""

    chosen = pyqtSignal(object)
    launched = pyqtSignal(object)
    CELL, ROW, GAP, ICON = 132, 156, 28, 88

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.tools, self.tiles, self.headers = [], [], []
        self.hover = None
        self.setMouseTracking(True)

    def set_tools(self, tools) -> None:
        self.tools = tools
        self.hover = None
        self.relayout()

    def relayout(self) -> None:
        groups: dict[str, list] = {}
        for tool in self.tools:
            groups.setdefault(tool.category, []).append(tool)
        columns = max(1, (self.width() - 24) // self.CELL)
        self.tiles, self.headers = [], []
        x, y, row_height = 12, 8, 0
        for category in sorted(groups, key=lambda c: (ORDER.index(c) if c in ORDER else len(ORDER), c)):
            items = groups[category]
            wide = min(len(items), columns)
            width = max(wide * self.CELL, 190)  # room for the heading
            height = 38 + ((len(items) - 1) // columns + 1) * self.ROW
            if x > 12 and x + width > self.width() - 12:  # next shelf
                x, y, row_height = 12, y + row_height, 0
            self.headers.append((category, len(items), x, y))
            for i, tool in enumerate(items):
                self.tiles.append((QRectF(x + (i % columns) * self.CELL, y + 38 + (i // columns) * self.ROW,
                                          self.CELL, self.ROW - 8), tool))
            x += width + self.GAP
            row_height = max(row_height, height)
        self.setMinimumHeight(y + row_height + 12)
        self.update()

    def resizeEvent(self, _) -> None:
        self.relayout()

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        if not self.tools:
            p.setPen(QColor("#7d89a8"))
            p.setFont(font(16))
            p.drawText(self.rect(), Qt.AlignCenter, "No tools match.")
            return
        for category, count, x, y in self.headers:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(colors_for(category)[0]))
            p.drawRoundedRect(QRectF(x, y + 6, 5, 18), 2, 2)
            p.setPen(QColor("#eef2f8"))
            p.setFont(font(17, True))
            p.drawText(x + 14, y + 21, category)
            after = x + 24 + p.fontMetrics().horizontalAdvance(category)
            p.setFont(font(13))
            p.setPen(QColor("#66738f"))
            p.drawText(after, y + 21, f"{count} tool{'s' if count > 1 else ''}")
        for rect, tool in self.tiles:
            selected = self.window_.current and self.window_.current.name == tool.name
            if selected or self.hover == tool.name:
                p.setPen(QPen(QColor("#4f6bd8"), 1) if selected else Qt.NoPen)
                p.setBrush(QColor("#1b2440"))
                p.drawRoundedRect(rect.adjusted(3, -4, -3, 0), 16, 16)
            icon = QRectF(rect.center().x() - self.ICON / 2, rect.top() + 6, self.ICON, self.ICON)
            paint_icon(p, icon, tool, self.window_.pictures.get(tool.name),
                       self.window_.is_running(tool.name), tool.name in self.window_.new)
            p.setFont(font(14, True))
            p.setPen(QColor("#eef2f8" if tool.state in (catalog.READY, catalog.SETUP) else "#8b97b5"))
            title = p.fontMetrics().elidedText(tool.title, Qt.ElideRight, self.CELL - 8)
            p.drawText(QRectF(rect.x(), icon.bottom() + 8, rect.width(), 20), Qt.AlignCenter, title)
            p.setFont(font(12))
            p.setPen(QColor("#66738f"))
            p.drawText(QRectF(rect.x(), icon.bottom() + 28, rect.width(), 16), Qt.AlignCenter, tool.number)

    def tool_at(self, pos):
        return next((tool for rect, tool in self.tiles if rect.contains(QPointF(pos))), None)

    def mouseMoveEvent(self, event) -> None:
        tool = self.tool_at(event.pos())
        name = tool.name if tool else None
        if name != self.hover:
            self.hover = name
            self.setCursor(Qt.PointingHandCursor if tool else Qt.ArrowCursor)
            self.setToolTip(tool.summary if tool else "")
            self.update()

    def mousePressEvent(self, event) -> None:
        tool = self.tool_at(event.pos())
        if tool and event.button() == Qt.LeftButton:
            self.chosen.emit(tool)

    def mouseDoubleClickEvent(self, event) -> None:
        tool = self.tool_at(event.pos())
        if tool and event.button() == Qt.LeftButton:
            self.launched.emit(tool)


class BigIcon(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.setFixedSize(118, 118)

    def paintEvent(self, _) -> None:
        tool = self.window_.current
        if tool:
            p = QPainter(self)
            p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            paint_icon(p, QRectF(8, 12, 96, 96), tool, self.window_.pictures.get(tool.name),
                       self.window_.is_running(tool.name))


STYLE = """
QMainWindow, QWidget#root, QWidget#grid { background: #0d1222; }
QScrollArea, QScrollArea > QWidget > QWidget { background: #0d1222; border: 0; }
QLabel { color: #eef2f8; background: transparent; }
QLabel#muted { color: #8b97b5; }
QLineEdit { background: #182038; border: 1px solid #2a3553; border-radius: 20px; padding: 9px 18px; color: #eef2f8; font-size: 15px; }
QPushButton { background: #182038; border: 1px solid #2a3553; border-radius: 19px; min-height: 38px; padding: 0 18px; color: #eef2f8; font-size: 14px; }
QPushButton:hover { background: #222c4a; }
QPushButton:disabled { color: #5d6b85; }
QPushButton#primary { background: #10b981; border: 0; color: #04241c; font-weight: 700; }
QPushButton#primary:disabled { background: #23304d; color: #7d89a8; }
QPushButton#stop { background: #e11d48; border: 0; font-weight: 700; }
QPushButton#stop:disabled { background: #23304d; color: #5d6b85; }
QPushButton#side { text-align: left; border: 0; background: transparent; border-radius: 10px; font-size: 15px; }
QPushButton#side:checked { background: #26325a; font-weight: 700; }
QFrame#panel { background: #141b2e; border: 1px solid #27324b; border-radius: 18px; }
QPlainTextEdit { background: #090d18; color: #c5d0e7; border: 0; border-radius: 10px; padding: 8px; font-family: monospace; font-size: 12px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #2a3553; border-radius: 3px; min-height: 40px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; height: 0; }
QToolTip { background: #182038; color: #eef2f8; border: 1px solid #2a3553; }
QMessageBox { background: #141b2e; }
"""

STATE_TEXT = {catalog.READY: "Ready", catalog.SETUP: "Needs setup: its Python environment is missing",
              catalog.INSTALL: "Not installed", catalog.SOURCE: "Source only: nothing to launch here"}


class ToolboxWindow(QMainWindow):
    """Icon grid with category filters, a detail panel, process control and logs."""

    def __init__(self, base_dir: Path = BASE_DIR, seen_file: Path = SEEN_FILE):
        super().__init__()
        self.base_dir, self.root, self.seen_file = base_dir, base_dir.parent, seen_file
        self.tools, self.current, self.filter = [], None, "All tools"
        self.processes: dict[str, QProcess] = {}
        self.logs: dict[str, str] = {}
        self.pictures: dict[str, QPixmap] = {}
        self.new: set[str] = set()
        self.fetcher = None
        self.stopping: set[str] = set()
        self.setWindowTitle("Small Toolbox")
        self.resize(1280, 800)
        self.setMinimumSize(900, 560)
        self._build_ui()
        self.refresh_tools()
        timer = QTimer(self)  # new branches and finished installs show up by themselves
        timer.timeout.connect(self.refresh_tools)
        timer.start(15000)

    # ── layout ──
    def _button(self, text, slot, name=""):
        button = QPushButton(text)
        button.setObjectName(name)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(slot)
        return button

    def _label(self, size, bold=False, muted=False):
        label = QLabel()
        label.setWordWrap(True)
        label.setStyleSheet(f"font-size: {size}px; font-weight: {700 if bold else 400};")
        if muted:
            label.setObjectName("muted")
        return label

    def _build_ui(self) -> None:
        self.setStyleSheet(STYLE)
        root = QWidget()
        root.setObjectName("root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(14)

        top = QHBoxLayout()
        title = self._label(24, True)
        title.setText("Small Toolbox")
        title.setWordWrap(False)
        top.addWidget(title)
        top.addSpacing(30)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search tools...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.show_tools)
        top.addWidget(self.search, 1)
        top.addSpacing(30)
        self.refresh_button = self._button("Refresh", self.fetch_and_refresh)
        top.addWidget(self.refresh_button)
        top.addWidget(self._button("Folder", self.open_script_folder))
        outer.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(14)
        side = QWidget()
        side.setFixedWidth(180)
        self.side = QVBoxLayout(side)
        self.side.setContentsMargins(0, 0, 0, 0)
        self.side.setSpacing(2)
        self.side_group = QButtonGroup(self)
        body.addWidget(side)

        self.grid = Grid(self)
        self.grid.setObjectName("grid")
        self.grid.chosen.connect(self.select_tool)
        self.grid.launched.connect(self.activate)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(self.grid)
        body.addWidget(scroll, 1)

        self.panel = QFrame()
        self.panel.setObjectName("panel")
        self.panel.setFixedWidth(370)
        panel = QVBoxLayout(self.panel)
        panel.setContentsMargins(20, 14, 20, 18)
        panel.setSpacing(9)
        head = QHBoxLayout()
        self.big_icon = BigIcon(self)
        head.addWidget(self.big_icon)
        head.addStretch()
        head.addWidget(self._button("✕", self.close_panel), 0, Qt.AlignTop)
        panel.addLayout(head)
        self.tool_title = self._label(22, True)
        self.tool_meta = self._label(13, muted=True)
        self.tool_summary = self._label(14)
        self.tool_can = self._label(14, muted=True)
        for widget in (self.tool_title, self.tool_meta, self.tool_summary, self.tool_can):
            panel.addWidget(widget)
        buttons = QHBoxLayout()
        self.main_button = self._button("Launch", lambda: self.activate(self.current), "primary")
        self.stop_button = self._button("Stop", self.stop_selected, "stop")
        self.source_button = self._button("Source", self.open_source)
        for button in (self.main_button, self.stop_button, self.source_button):
            buttons.addWidget(button)
        panel.addLayout(buttons)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("Output appears here.")
        panel.addWidget(self.output, 1)
        body.addWidget(self.panel)
        self.panel.hide()
        outer.addLayout(body, 1)

        self.message = self._label(12, muted=True)
        outer.addWidget(self.message)
        self.setCentralWidget(root)

    def _build_sidebar(self) -> None:
        for button in self.side_group.buttons():
            self.side_group.removeButton(button)
        while self.side.count():
            item = self.side.takeAt(0)
            if item.widget():
                item.widget().hide()  # deletion is deferred; do not let the old one show through
                item.widget().deleteLater()
        categories = sorted({t.category for t in self.tools},
                            key=lambda c: (ORDER.index(c) if c in ORDER else len(ORDER), c))
        for name in ["All tools", "Ready", "Running", None] + categories:
            if name is None:
                heading = self._label(11, True, True)
                heading.setText("\n   CATEGORIES")
                self.side.addWidget(heading)
                continue
            button = self._button(f"{name}   {len(self._matching(name))}", lambda _, n=name: self.set_filter(n), "side")
            button.setCheckable(True)
            button.setChecked(name == self.filter)
            self.side_group.addButton(button)
            self.side.addWidget(button)
        self.side.addStretch()

    # ── data ──
    def _matching(self, name: str) -> list:
        if name == "All tools":
            return self.tools
        if name == "Ready":
            return [t for t in self.tools if t.state == catalog.READY]
        if name == "Running":
            return [t for t in self.tools if self.is_running(t.name)]
        return [t for t in self.tools if t.category == name]

    def set_filter(self, name: str) -> None:
        self.filter = name
        self.show_tools()

    def show_tools(self, *_) -> None:
        query = self.search.text().casefold().strip()
        self.grid.set_tools([t for t in self._matching(self.filter)
                             if not query or query in f"{t.name} {t.title} {t.summary}".casefold()])

    def _mark_new(self) -> None:
        """NEW = appeared after the first run and not opened yet."""
        names = {t.name for t in self.tools}
        try:
            seen = set(json.loads(self.seen_file.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            seen = names
            self._save_seen(seen)
        self.new = names - seen

    def _save_seen(self, seen: set) -> None:
        try:
            self.seen_file.parent.mkdir(parents=True, exist_ok=True)
            self.seen_file.write_text(json.dumps(sorted(seen)), encoding="utf-8")
        except OSError:
            pass  # only the NEW badge depends on it

    def refresh_tools(self) -> None:
        tools = catalog.load_tools(self.root, self.base_dir)
        if tools == self.tools:
            return
        self.tools = tools
        for tool in tools:
            if tool.name not in self.pictures:
                data, picture = catalog.icon_bytes(self.root, tool.ref), QPixmap()
                if data and picture.loadFromData(data):
                    self.pictures[tool.name] = picture
        self._mark_new()
        if self.current:
            self.current = next((t for t in tools if t.name == self.current.name), None)
        self._build_sidebar()
        self.show_tools()
        self.update_panel()
        ready = sum(t.state == catalog.READY for t in tools)
        self.message.setText(f"{len(tools)} tools, {ready} ready. Click an icon for details, double-click to launch.")

    def fetch_and_refresh(self) -> None:
        """Ask origin for new branches, then rescan."""
        self.refresh_tools()
        if self.fetcher:
            return
        self.fetcher = QProcess(self)
        self.refresh_button.setEnabled(False)
        self.message.setText("Checking origin for new tools...")

        def done(*_):
            if not self.fetcher:
                return
            failed = self.fetcher.exitCode() != 0 or self.fetcher.error() == QProcess.FailedToStart
            self.fetcher.deleteLater()
            self.fetcher = None
            self.refresh_button.setEnabled(True)
            self.tools = []
            self.refresh_tools()
            if failed:
                self.message.setText("Could not reach origin; showing the branches already here.")

        self.fetcher.finished.connect(done)
        self.fetcher.errorOccurred.connect(done)
        self.fetcher.start("git", ["-C", str(self.root), "fetch", "--prune", "origin"])
        QTimer.singleShot(30000, lambda: self.fetcher and self.fetcher.kill())

    # ── detail panel ──
    def select_tool(self, tool) -> None:
        self.current = tool
        if tool.name in self.new:
            self.new.discard(tool.name)
            self._save_seen({t.name for t in self.tools} - self.new)
        self.panel.show()
        self.update_panel()

    def close_panel(self) -> None:
        self.current = None
        self.panel.hide()
        self.grid.update()

    def update_panel(self) -> None:
        tool = self.current
        if not tool:
            self.panel.hide()
            return
        running = self.is_running(tool.name)
        self.tool_title.setText(tool.title)
        self.tool_meta.setText(f"{tool.name}\n{'Running' if running else STATE_TEXT[tool.state]}")
        self.tool_summary.setText(tool.summary)
        self.tool_can.setText("\n".join(f"•  {line}" for line in tool.can))
        self.tool_can.setVisible(bool(tool.can))
        labels = {catalog.READY: "Launch", catalog.SETUP: "Set up", catalog.INSTALL: "Install",
                  catalog.SOURCE: "Launch"}
        self.main_button.setText("Running" if running else labels[tool.state])
        self.main_button.setEnabled(not running and tool.state != catalog.SOURCE)
        self.stop_button.setEnabled(running)
        self.source_button.setEnabled(bool(tool.ref))
        if self.output.toPlainText() != self.logs.get(tool.name, ""):
            self.output.setPlainText(self.logs.get(tool.name, ""))
            self.output.verticalScrollBar().setValue(self.output.verticalScrollBar().maximum())
        self.big_icon.update()
        self.grid.update()

    # ── actions ──
    def is_running(self, name: str) -> bool:
        process = self.processes.get(name)
        return process is not None and process.state() != QProcess.NotRunning

    def confirm(self, title: str, message: str) -> bool:
        return QMessageBox.question(self, title, message, QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) == QMessageBox.Yes

    def activate(self, tool) -> None:
        """Launch, set up or install, depending on the tool's state."""
        if not tool:
            return
        self.select_tool(tool)
        if self.is_running(tool.name):
            return
        if tool.state == catalog.READY and tool.script:
            program, arguments = command_for_tool(tool.script)
            self.start(tool, program, arguments, tool.script.path.parent)
        elif tool.state in (catalog.SETUP, catalog.INSTALL):
            what = ("Create the Python environment for" if tool.state == catalog.SETUP
                    else "Download the source, build and install")
            if self.confirm("Small Toolbox", f"{what} {tool.title}?\n\nThis downloads packages and can take "
                            "several minutes."):
                self.start(tool, "bash", ["-c", catalog.prepare_command(self.root, tool)], self.root)

    def open_source(self) -> None:
        tool = self.current
        command = tool and catalog.checkout_command(self.root, tool)
        if command:
            done = QProcess(self)
            done.start(command[0], command[1:])
            if not done.waitForFinished(30000) or done.exitCode() != 0:
                QMessageBox.warning(self, "Small Toolbox", "Could not check out the source:\n\n"
                                    + bytes(done.readAllStandardError()).decode("utf-8", "replace"))
                return
        if tool:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(catalog.source_dir(self.root, tool))))

    def start(self, tool, program: str, arguments: list, folder: Path) -> None:
        name = tool.name
        process = QProcess(self)
        process.setWorkingDirectory(str(folder.resolve()))
        process.setProcessChannelMode(QProcess.MergedChannels)
        process.readyReadStandardOutput.connect(lambda: self._read(name, process))
        process.finished.connect(lambda code, _status: self._finished(name, process, code))
        process.errorOccurred.connect(lambda error: self._error(name, process, error))
        self.processes[name] = process
        self.logs[name] = f"$ {program} {' '.join(arguments)}\n"
        process.start(program, arguments)
        self._state_changed()

    def _append(self, name: str, text: str) -> None:
        self.logs[name] = self.logs.get(name, "") + text
        if self.current and self.current.name == name:
            self.update_panel()

    def _read(self, name: str, process: QProcess) -> None:
        self._append(name, bytes(process.readAllStandardOutput()).decode("utf-8", "replace"))

    def _error(self, name: str, process: QProcess, error) -> None:
        if error == QProcess.Crashed and name in self.stopping:
            return  # that is just Stop doing its job
        self._append(name, f"\n[ERROR] {process.errorString()}\n")
        if error == QProcess.FailedToStart:  # finished() is not emitted then
            self.processes.pop(name, None)
            self._state_changed()

    def _finished(self, name: str, process: QProcess, code: int) -> None:
        self._read(name, process)
        self.processes.pop(name, None)
        process.deleteLater()
        stopped = name in self.stopping
        self.stopping.discard(name)
        result = "Stopped." if stopped else "Finished." if code == 0 else f"Exited with code {code}."
        self._append(name, f"\n[INFO] {result}\n")
        self._state_changed()

    def _state_changed(self) -> None:
        self.tools = []          # force a rescan: an install may have changed states
        self.refresh_tools()

    def stop_selected(self) -> None:
        if self.current and self.is_running(self.current.name):
            self.stopping.add(self.current.name)
            self.processes[self.current.name].terminate()
            self._append(self.current.name, "\n[INFO] Stop requested.\n")

    def open_script_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(platform_folder(self.base_dir))))

    def closeEvent(self, event) -> None:
        running = [p for p in self.processes.values() if p.state() != QProcess.NotRunning]
        if running:
            if not self.confirm("Tools are running", "Stop running tools and close the toolbox?"):
                event.ignore()
                return
            for process in running:
                process.kill()
        event.accept()


def quit_on_ctrl_c(app: QApplication, window: ToolboxWindow) -> None:
    """Make Ctrl+C in the terminal stop the running tools and close the toolbox."""

    def stop(*_) -> None:
        for process in list(window.processes.values()):
            if process.state() != QProcess.NotRunning:
                process.kill()
                process.waitForFinished(2000)
        app.quit()

    signal.signal(signal.SIGINT, stop)
    # Python only runs signal handlers between Python instructions, so wake it regularly.
    wake = QTimer(app)
    wake.timeout.connect(lambda: None)
    wake.start(200)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Small Toolbox")
    app.setStyle("Fusion")
    app.setDesktopFileName("small-toolbox")
    app.setWindowIcon(QIcon(str(BASE_DIR / "icon.png")))
    window = ToolboxWindow()
    quit_on_ctrl_c(app, window)
    window.show()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
