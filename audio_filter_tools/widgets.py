"""Widgets for the redesigned window (see docs/design/song_sync_redesign.svg)."""
import collections
import html
import re
import time
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

from PyQt5.QtCore import QAbstractTableModel, QModelIndex, QRectF, QSortFilterProxyModel, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QTextCharFormat, QTextCursor
from PyQt5.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .models import SongRecord
from .song_matcher import NUMBER_PREFIX_RE
from .storage import location_info


def card_frame() -> QFrame:
    frame = QFrame()
    frame.setObjectName("Card")
    return frame


def label(text: str = "", name: str = "", rich: bool = False) -> QLabel:
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    widget.setTextFormat(Qt.RichText if rich else Qt.PlainText)
    return widget


def set_chip(widget: QLabel, text: str, fg: str, bg: str) -> None:
    widget.setText(text)
    widget.setVisible(bool(text))
    widget.setStyleSheet(
        f"background: {bg}; color: {fg}; border-radius: 4px; padding: 1px 6px; font-size: 11px; font-weight: 700;"
    )


def display_artist_title(stem: str) -> Tuple[str, str]:
    """Readable artist and title from a file name (the match key itself is normalised)."""
    clean = NUMBER_PREFIX_RE.sub("", stem).strip().replace(" _ ", ", ")
    for sep in (" - ", " – ", " — ", "-", "–", "—"):
        if sep in clean:
            left, right = clean.split(sep, 1)
            left, right = " ".join(left.replace("_", " ").split()), " ".join(right.replace("_", " ").split())
            if left and right:
                return left, right
    return "", " ".join(clean.replace("_", " ").split())


def short_reason(error: str) -> str:
    """A few words for the status column; the full error goes in the tooltip."""
    match = re.search(r"path is (\d+) characters", error)
    if match:
        return f"Path too long ({match.group(1)})"
    low = error.lower()
    if "permission denied" in low or "access is denied" in low or "read-only" in low:
        return "No write permission"
    if "no devices" in low or "device offline" in low or "device not found" in low or "device unauthorized" in low:
        return "Phone disconnected"
    if "no such file" in low or "not found" in low:
        return "File not found"
    if "timed out" in low:
        return "Timed out"
    first = error.strip().splitlines()[0] if error.strip() else "Failed"
    return first if len(first) <= 48 else first[:47] + "…"


def format_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{max(seconds, 1)} s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60} min"


# --------------------------------------------------------------------------- folder card


class FolderCard(QFrame):
    """One side of the comparison: what the folder is, its path, and the last scan result."""

    path_changed = pyqtSignal()

    def __init__(self, letter: str, color: str, placeholder: str):
        super().__init__()
        self.setObjectName("Card")
        # Keep the card's natural height: when the window is short, the table shrinks instead.
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(8)
        badge = QLabel(letter)
        badge.setAlignment(Qt.AlignCenter)
        badge.setFixedSize(24, 24)
        badge.setStyleSheet(f"background: {color}; color: white; border-radius: 12px; font-weight: 700; font-size: 13px;")
        top.addWidget(badge)
        self.title = label("Not set", "CardTitle")
        top.addWidget(self.title)
        self.chip = QLabel()
        top.addWidget(self.chip)
        top.addStretch(1)
        self.detail = label("", "Small")
        top.addWidget(self.detail)
        layout.addLayout(top)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.edit = QLineEdit()
        self.edit.setObjectName("PathEdit")
        self.edit.setPlaceholderText(placeholder)
        self.edit.textChanged.connect(self._on_text_changed)
        self.edit.editingFinished.connect(lambda: self.refresh_location(resolve=True))
        row.addWidget(self.edit, 1)
        self.browse = QPushButton("Browse")
        self.browse.clicked.connect(self._browse)
        row.addWidget(self.browse)
        layout.addLayout(row)

        footer = QHBoxLayout()
        footer.setSpacing(6)
        self.count = label("", "")
        self.count.setStyleSheet("font-weight: 700; font-size: 13px;")
        self.info = label("Not scanned yet", "Small")
        self.writable = label("")
        footer.addWidget(self.count)
        footer.addWidget(self.info)
        footer.addWidget(self.writable)
        footer.addStretch(1)
        layout.addLayout(footer)
        self.refresh_location(resolve=False)

    def path(self) -> str:
        return self.edit.text().strip()

    def set_path(self, text: str) -> None:
        self.edit.setText(text)
        self.refresh_location(resolve=True)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Folder", self.path())
        if folder:
            self.set_path(folder)

    def _on_text_changed(self) -> None:
        self.refresh_location(resolve=False)
        self.clear_results()
        self.path_changed.emit()

    def refresh_location(self, resolve: bool) -> None:
        info = location_info(self.path(), resolve=resolve)
        self.title.setText(info.title)
        fg, bg = theme.KIND_COLORS.get(info.kind, (theme.MUTED, "#e9edf3"))
        set_chip(self.chip, info.chip, fg, bg)
        if resolve or not info.detail:
            self.detail.setText(info.detail)

    def clear_results(self) -> None:
        self.count.setText("")
        self.info.setText("Not scanned yet")
        self.writable.setText("")
        self.writable.setToolTip("")

    def set_results(self, songs: int, seconds: float, write_error: Optional[str]) -> None:
        self.count.setText(f"{songs:,} songs")
        self.info.setText(f"· scanned {time.strftime('%H:%M')} in {seconds:.1f} s ·")
        if write_error is None:
            self.writable.setText("✓ writable")
            self.writable.setStyleSheet(f"color: {theme.OK}; font-weight: 700; font-size: 13px;")
            self.writable.setToolTip("")
        else:
            self.writable.setText("✕ read-only")
            self.writable.setStyleSheet(f"color: {theme.ERROR}; font-weight: 700; font-size: 13px;")
            self.writable.setToolTip(write_error)

    def set_editable(self, editable: bool) -> None:
        self.edit.setEnabled(editable)
        self.browse.setEnabled(editable)


class PathRow(QWidget):
    """A plain label + path field + Browse row (Merge and Clean up tabs)."""

    def __init__(self, text: str, placeholder: str = "Local, network share, or adb:/sdcard/Music"):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        caption = QLabel(text)
        caption.setMinimumWidth(80)
        layout.addWidget(caption)
        self.edit = QLineEdit()
        self.edit.setObjectName("PathEdit")
        self.edit.setPlaceholderText(placeholder)
        layout.addWidget(self.edit, 1)
        self.browse = QPushButton("Browse")
        self.browse.clicked.connect(self._browse)
        layout.addWidget(self.browse)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Folder", self.text())
        if folder:
            self.edit.setText(folder)

    def text(self) -> str:
        return self.edit.text().strip()


# --------------------------------------------------------------------------- summary tiles


class SummaryTile(QFrame):
    clicked = pyqtSignal(str)

    def __init__(self, group: str, color: str, caption: str, clickable: bool = True):
        super().__init__()
        self.setObjectName("Tile")
        self.group = group
        self.clickable = clickable
        self.setProperty("selected", False)
        self.setMinimumWidth(170)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 10, 18, 10)
        layout.setSpacing(0)
        self.number = label("–", "TileNumber")
        self.number.setStyleSheet(f"color: {color};")
        layout.addWidget(self.number)
        self.caption = label(caption, "Small")
        layout.addWidget(self.caption)
        if clickable:
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip("Click to show only these songs; click again to show all")

    def set_value(self, value: Optional[int]) -> None:
        self.number.setText("–" if value is None else f"{value:,}")

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self.clickable and event.button() == Qt.LeftButton:
            self.clicked.emit(self.group)
        super().mousePressEvent(event)


# --------------------------------------------------------------------------- song table

GROUP_LABELS = {"a": "A only", "b": "B only", "diff": "Tags differ", "move": "Wrong place", "changed": "Changed"}
STATE_COLORS = {
    "running": theme.ACCENT,
    "done": theme.OK,
    "failed": theme.ERROR,
    "waiting": theme.MUTED,
    "skipped": theme.MUTED,
    "differs": theme.DIFF,
}
COL_CHECK, COL_SIDE, COL_ARTIST, COL_TITLE, COL_FOLDER, COL_STATUS = range(6)
HEADERS = ["", "SIDE", "ARTIST", "TITLE", "FOLDER", "STATUS"]


@dataclass
class SongRow:
    group: str  # "a", "b", "diff", or in Folder structure mode also "move" and "changed"
    record: SongRecord
    other: Optional[SongRecord] = None  # the B-side record of a "diff" row, the A-side one of "move"/"changed"
    checked: bool = True
    checkable: bool = True
    state: str = ""  # "", "waiting", "running", "done", "failed", "skipped", "differs"
    status: str = ""
    tooltip: str = ""
    difference: object = None  # tag_compare.Difference for "diff" rows
    folder: str = ""  # FOLDER column text, when not the record's own folder
    payload: object = None  # mirror.Move / Change / target path in Folder structure mode
    artist: str = ""
    title: str = ""
    search: str = ""

    @property
    def pending(self) -> bool:
        """Selected and not finished yet: what the Copy / Delete buttons will act on."""
        return self.checkable and self.checked and self.state != "done"


class SongTableModel(QAbstractTableModel):
    checks_changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.rows: List[SongRow] = []
        self._index: Dict[Tuple[str, str], int] = {}

    # -- content
    def set_rows(self, rows: List[SongRow]) -> None:
        self.beginResetModel()
        for row in rows:
            row.artist, row.title = display_artist_title(row.record.stem)
            folder = row.folder or row.record.relative_folder
            row.search = " ".join([row.artist, row.title, folder, row.record.file_name]).casefold()
        self.rows = rows
        self._index = {(row.group, row.record.path): i for i, row in enumerate(rows)}
        self.endResetModel()
        self.checks_changed.emit()

    def clear(self) -> None:
        self.set_rows([])

    def find(self, group: str, path: str) -> Optional[int]:
        return self._index.get((group, path))

    def set_state(self, row_number: int, state: str, status: str, tooltip: str = "") -> None:
        row = self.rows[row_number]
        row.state, row.status, row.tooltip = state, status, tooltip
        self.dataChanged.emit(self.index(row_number, 0), self.index(row_number, len(HEADERS) - 1))

    def set_checked(self, row_numbers: Iterable[int], checked: bool) -> None:
        changed = False
        for number in row_numbers:
            row = self.rows[number]
            if row.checkable and row.checked != checked:
                row.checked = checked
                changed = True
        if changed:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, len(HEADERS) - 1))
            self.checks_changed.emit()

    # -- Qt model API
    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):  # noqa: N802
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return HEADERS[section]
        return None

    def flags(self, index):
        base = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if index.column() == COL_CHECK and self.rows[index.row()].checkable:
            base |= Qt.ItemIsUserCheckable
        return base

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        column = index.column()
        if role == Qt.CheckStateRole and column == COL_CHECK and row.checkable:
            return Qt.Checked if row.checked else Qt.Unchecked
        if role == Qt.DisplayRole:
            if column == COL_SIDE:
                return GROUP_LABELS[row.group]
            if column == COL_ARTIST:
                return row.artist
            if column == COL_TITLE:
                return row.title
            if column == COL_FOLDER:
                return row.folder or row.record.relative_folder or "(top folder)"
            if column == COL_STATUS:
                return row.status
            return None
        if role == Qt.ForegroundRole:
            if column == COL_STATUS and row.state in STATE_COLORS:
                return QColor(STATE_COLORS[row.state])
            if column == COL_FOLDER or (row.checkable and not row.checked):
                return QColor(theme.MUTED)
            return None
        if role == Qt.BackgroundRole and row.state == "failed":
            return QColor(theme.ERROR_SOFT)
        if role == Qt.ToolTipRole:
            if column == COL_STATUS and row.tooltip:
                return row.tooltip
            if row.other is not None:
                if row.group in ("move", "changed"):  # the row's record is the B song
                    return f"A: {row.other.path}\nB: {row.record.path}"
                return f"A: {row.record.path}\nB: {row.other.path}"
            return row.record.path
        if role == Qt.UserRole:  # sort key
            if column == COL_CHECK:
                return int(row.checked)
            return self.data(index, Qt.DisplayRole) or ""
        return None

    def setData(self, index, value, role=Qt.EditRole):  # noqa: N802
        if role == Qt.CheckStateRole and index.column() == COL_CHECK:
            self.set_checked([index.row()], value == Qt.Checked)
            return True
        return False


class SongFilterProxy(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.group: Optional[str] = None
        self.text = ""
        self.setSortRole(Qt.UserRole)
        self.setSortCaseSensitivity(Qt.CaseInsensitive)

    def set_group(self, group: Optional[str]) -> None:
        self.group = group
        self.invalidateFilter()

    def set_text(self, text: str) -> None:
        self.text = text.strip().casefold()
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row, source_parent) -> bool:  # noqa: N802
        row = self.sourceModel().rows[source_row]
        if self.group and row.group != self.group:
            return False
        return all(word in row.search for word in self.text.split())


class SidePillDelegate(QStyledItemDelegate):
    """Draws the SIDE column as a small coloured pill."""

    def paint(self, painter: QPainter, option, index) -> None:
        row = index.model().sourceModel().rows[index.model().mapToSource(index).row()]
        fg, bg = theme.GROUP_COLORS[row.group]
        painter.save()
        if option.state & QStyle.State_Selected:
            painter.fillRect(option.rect, option.palette.highlight())
        elif row.state == "failed":
            painter.fillRect(option.rect, QColor(theme.ERROR_SOFT))
        text = index.data(Qt.DisplayRole) or ""
        font = painter.font()
        font.setBold(True)
        font.setPixelSize(11)
        painter.setFont(font)
        width = painter.fontMetrics().horizontalAdvance(text) + 18
        height = 20
        rect = QRectF(option.rect.left() + 6, option.rect.center().y() - height / 2 + 1, width, height)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(bg))
        painter.drawRoundedRect(rect, 10, 10)
        painter.setPen(QColor(fg))
        painter.drawText(rect, Qt.AlignCenter, text)
        painter.restore()


# --------------------------------------------------------------------------- progress panel


class ProgressPanel(QFrame):
    pause_clicked = pyqtSignal()
    cancel_clicked = pyqtSignal()
    retry_clicked = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 12, 12, 12)
        layout.setSpacing(10)
        text_column = QVBoxLayout()
        text_column.setSpacing(8)
        heading = QHBoxLayout()
        heading.setSpacing(10)
        self.title = label("", "CardTitle")
        self.detail = label("", "Muted", rich=True)
        heading.addWidget(self.title)
        heading.addWidget(self.detail, 1)
        text_column.addLayout(heading)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        text_column.addWidget(self.bar)
        layout.addLayout(text_column, 1)

        self.pause = QPushButton("Pause")
        self.pause.clicked.connect(self.pause_clicked)
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(self.cancel_clicked)
        self.retry = QPushButton("Retry failed")
        self.retry.setObjectName("DangerSoft")
        self.retry.clicked.connect(self.retry_clicked)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.hide)
        for button in (self.pause, self.cancel, self.retry, self.close_button):
            layout.addWidget(button)
        self.started = 0.0
        self.paused = False
        self.hide()

    def start(self, title: str) -> None:
        self.started = time.monotonic()
        self.paused = False
        self.title.setText(title)
        self.detail.setText("Starting…")
        self.bar.setRange(0, 0)  # busy until the first progress report
        self.pause.setText("Pause")
        for button, visible in ((self.pause, True), (self.cancel, True), (self.retry, False), (self.close_button, False)):
            button.setVisible(visible)
            button.setEnabled(True)
        self.show()

    def set_phase(self, text: str) -> None:
        self.title.setText(text)

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        self.pause.setText("Resume" if paused else "Pause")
        if paused:
            self.detail.setText("Paused")

    def set_progress(self, done: int, total: int, failed: int = 0) -> None:
        if self.paused:
            return
        if total <= 0:
            self.bar.setRange(0, 0)
            self.detail.setText("Working…")
            return
        self.bar.setRange(0, total)
        self.bar.setValue(min(done, total))
        parts = [f"{done:,} of {total:,}"]
        if failed:
            parts.append(f"<span style='color:{theme.ERROR}; font-weight:700'>{failed:,} failed</span>")
        elapsed = time.monotonic() - self.started
        if done and elapsed > 3 and done < total:
            parts.append(f"about {format_duration(elapsed / done * (total - done))} left")
        self.detail.setText("  ·  ".join(parts))

    def finish(self, summary: str, failed: int = 0, can_retry: bool = False) -> None:
        self.title.setText(summary)
        if self.bar.maximum() == 0:
            self.bar.setRange(0, 1)
            self.bar.setValue(1)
        self.detail.setText(f"took {format_duration(time.monotonic() - self.started)}")
        self.pause.hide()
        self.cancel.hide()
        self.retry.setText(f"Retry {failed:,} failed")
        self.retry.setVisible(bool(failed and can_retry))
        self.close_button.show()


# --------------------------------------------------------------------------- log drawer

LOG_COLORS = {"info": "#c9cfdb", "ok": "#8fdcb0", "warn": "#ffd08a", "error": "#ff9b9b"}


class LogDrawer(QFrame):
    """Collapsible log at the bottom of the window; the full log stays in logs/."""

    open_log_file = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setObjectName("LogDrawer")
        self.entries = collections.deque(maxlen=5000)
        self.errors = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(4)

        header = QHBoxLayout()
        header.setSpacing(6)
        self.toggle = QPushButton("▾ LOG")
        self.toggle.setObjectName("LogButton")
        self.toggle.clicked.connect(lambda: self.set_expanded(not self.view.isVisible()))
        header.addWidget(self.toggle)
        self.show_all = QPushButton("All")
        self.show_errors = QPushButton("Errors (0)")
        group = QButtonGroup(self)
        for button in (self.show_all, self.show_errors):
            button.setObjectName("LogButton")
            button.setCheckable(True)
            group.addButton(button)
            header.addWidget(button)
            button.clicked.connect(self._rerender)
        self.show_all.setChecked(True)
        header.addStretch(1)
        self.last_line = label("", "")
        self.last_line.setStyleSheet("color: #9aa3b5; font-size: 12px;")
        header.addWidget(self.last_line, 3)
        link = QPushButton("Open logs/debug.log")
        link.setObjectName("LogLink")
        link.setCursor(Qt.PointingHandCursor)
        link.clicked.connect(self.open_log_file)
        header.addWidget(link)
        layout.addLayout(header)

        self.view = QPlainTextEdit()
        self.view.setObjectName("LogView")
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(5000)
        self.view.setMinimumHeight(30)
        self.view.setMaximumHeight(120)
        layout.addWidget(self.view)

    def set_expanded(self, expanded: bool) -> None:
        self.view.setVisible(expanded)
        self.toggle.setText("▾ LOG" if expanded else "▸ LOG")
        self.last_line.setVisible(not expanded)

    def add(self, message: str, level: str = "info") -> None:
        stamp = time.strftime("%H:%M:%S")
        self.entries.append((stamp, level, message))
        if level == "error":
            self.errors += 1
            self.show_errors.setText(f"Errors ({self.errors:,})")
        first_line = message.splitlines()[0] if message else ""
        self.last_line.setText(first_line[:140])
        if self.show_all.isChecked() or level == "error":
            self._append(stamp, level, message)

    def _append(self, stamp: str, level: str, message: str) -> None:
        cursor = self.view.textCursor()
        cursor.movePosition(QTextCursor.End)
        if not self.view.document().isEmpty():
            cursor.insertBlock()
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(LOG_COLORS.get(level, LOG_COLORS["info"])))
        cursor.insertText(f"{stamp}  {message}", fmt)
        bar = self.view.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _rerender(self) -> None:
        self.view.clear()
        errors_only = self.show_errors.isChecked()
        for stamp, level, message in self.entries:
            if not errors_only or level == "error":
                self._append(stamp, level, message)


# --------------------------------------------------------------------------- device indicator

DEVICE_STYLES = {
    "ok": (theme.OK, "#e8f6ef", "#17784a"),
    "warn": ("#d98a1c", "#fdf1de", "#8a5a10"),
    "off": ("#9aa1b0", "#eceff3", theme.MUTED),
}


class DevicePill(QLabel):
    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.RichText)
        self.set_state("off", "Checking for a phone…")

    def set_state(self, kind: str, text: str) -> None:
        dot, bg, fg = DEVICE_STYLES.get(kind, DEVICE_STYLES["off"])
        self.setText(f"<span style='color:{dot}'>●</span>&nbsp; {html.escape(text)}")
        self.setStyleSheet(f"background: {bg}; color: {fg}; border-radius: 15px; padding: 5px 14px; font-size: 13px;")


# --------------------------------------------------------------------------- tag differences


class ElidedLabel(QLabel):
    """One line of text that ends in "…" when too narrow; the full text is in the tooltip."""

    def __init__(self, text: str = "", object_name: str = ""):
        super().__init__()
        if object_name:
            self.setObjectName(object_name)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802 - Qt naming
        self._full = text
        self.setToolTip(text)
        self._elide()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        width = max(self.width(), 10)
        super().setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, width))


class TagDiffPanel(QFrame):
    """Field-by-field tags of the selected song: A next to B, differences highlighted."""

    def __init__(self):
        super().__init__()
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(6)
        self.title = ElidedLabel("", "CardTitle")
        layout.addWidget(self.title)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["FIELD", "A", "B"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionResizeMode(0, header.ResizeToContents)
        header.setSectionResizeMode(1, header.Stretch)
        header.setSectionResizeMode(2, header.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setMinimumHeight(32)
        layout.addWidget(self.table, 1)
        self.footer = QHBoxLayout()
        self.footer.setSpacing(8)
        layout.addLayout(self.footer)
        self.clear()

    def clear(self) -> None:
        self.title.setText("Tag differences: select a song with different tags")
        self.table.setRowCount(0)

    def show_row(self, row: "SongRow") -> None:
        difference = row.difference
        if difference is None:
            self.clear()
            return
        name = f"{row.artist} – {row.title}" if row.artist else row.title
        self.title.setText(f"{name}  ·  {difference.detail}")
        rows = sorted(difference.rows, key=lambda item: not item.differs)  # differences first
        self.table.setRowCount(len(rows))
        for number, item in enumerate(rows):
            cells = [item.label, item.a_text, item.b_text]
            for column, text in enumerate(cells):
                cell = QTableWidgetItem(text)
                cell.setToolTip(text)
                if item.differs:
                    cell.setBackground(QColor(theme.DIFF_SOFT))
                    font = cell.font()
                    font.setBold(column == 0)
                    cell.setFont(font)
                else:
                    cell.setForeground(QColor(theme.MUTED))
                self.table.setItem(number, column, cell)
