import logging
import shutil
import subprocess
import sys
import threading
import time
import traceback
from collections import Counter
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Callable, List, Optional

from PyQt5.QtCore import QObject, QSettings, Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QFont
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableView,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from . import mirror, theme
from .config import INSTALLED_DIR, LOG_DIR
from .control import JobControl
from .jobs import JobBridge, start_job
from .logging_setup import setup_logging
from .operations import (
    NUMBERED_COPY_RE,
    cleanup_internal_duplicates,
    delete_records,
    merge_records,
    sync_records,
    sync_tag_records,
)
from .platforms import current_platform_label
from .scanner import diff_records, duplicate_groups, matched_groups, scan_storage
from .storage import StorageError
from .tag_compare import compare_tags
from .widgets import (
    COL_ARTIST,
    COL_CHECK,
    COL_FOLDER,
    COL_SIDE,
    COL_STATUS,
    COL_TITLE,
    DevicePill,
    FolderCard,
    LogDrawer,
    PathRow,
    ProgressPanel,
    SidePillDelegate,
    SongFilterProxy,
    SongRow,
    SongTableModel,
    SummaryTile,
    TagDiffPanel,
    card_frame,
    label,
    short_reason,
)

LOGGER = logging.getLogger(__name__)

# (value, label) of the Compare drop-down.
COMPARE_MODES = [
    ("tags", "Tag info", "Also compare the cover image and lyrics of songs on both sides"),
    ("names", "Names only", "Compare only the artist + title in the file name"),
    ("folders", "Folder structure", "Make B a mirror of A: the same sub-folders and the same files at the same place"),
]
MODE_NOTES = {
    "names": "Songs match when the artist + title in the file name are the same, whatever the folder or format.",
    "tags": "Also compares the cover image and lyrics of every song on both sides (other tags are ignored) "
    "and lists the ones that differ. Sync copies the cover and lyrics across; nothing else is changed.",
    "folders": "A is the master: B gets every sub-folder and file of A at the same place. Songs B has in another "
    "folder are moved, changed files are replaced, covers, lyrics and other files are copied too. "
    "Songs only on B are deleted only when you tick them. A is never changed.",
}
OLD_MODE_NAMES = {"all": "tags"}


@dataclass
class ScanResult:
    mode: str
    a_storage: object = None
    b_storage: object = None
    a_records: list = field(default_factory=list)
    b_records: list = field(default_factory=list)
    a_seconds: float = 0.0
    b_seconds: float = 0.0
    a_write_error: Optional[str] = None
    b_write_error: Optional[str] = None
    a_only: list = field(default_factory=list)
    b_only: list = field(default_factory=list)
    differences: list = field(default_factory=list)
    same: int = 0
    plan: object = None  # mirror.MirrorPlan in Folder structure mode
    other_files: list = field(default_factory=list)  # mirror.OtherFile still to copy
    new_dirs: list = field(default_factory=list)  # folders still to create on B


def songs(count: int) -> str:
    return f"{count:,} song" if count == 1 else f"{count:,} songs"


def plural(count: int, word: str) -> str:
    return f"{count:,} {word}" if count == 1 else f"{count:,} {word}s"


def size_text(size: int) -> str:
    if size < 0:
        return "?"
    if size < 1024:
        return f"{size} bytes"
    if size < 1024 * 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def mirror_folder(relative_path: str) -> str:
    return relative_path.rsplit("/", 1)[0] if "/" in relative_path else ""


class DeviceBridge(QObject):
    result = pyqtSignal(str, str)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Audio Filter Tools")
        # Minimum height comes from the layout, so nothing is ever squeezed or clipped.
        self.setMinimumWidth(1000)
        self.settings = QSettings("SmallToolbox", "AudioFilterTools")
        self.scan: Optional[ScanResult] = None
        self.job: Optional[SimpleNamespace] = None
        self.retry_action: Optional[Callable[[], None]] = None
        self._bridges: List[JobBridge] = []  # keep recent bridges alive until their queued signals arrive

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(12)
        layout.addLayout(self._build_header())

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        self.tabs.addTab(self._build_sync_tab(), "Song Sync")
        self.tabs.addTab(self._build_merge_tab(), "Merge folders")
        self.tabs.addTab(self._build_cleanup_tab(), "Clean up folder")
        layout.addWidget(self.tabs, 1)

        self.progress = ProgressPanel()
        self.progress.pause_clicked.connect(self.toggle_pause)
        self.progress.cancel_clicked.connect(self.cancel_job)
        self.progress.retry_clicked.connect(self.retry_failed)
        layout.addWidget(self.progress)

        self.log_drawer = LogDrawer()
        self.log_drawer.open_log_file.connect(self.open_log_file)
        layout.addWidget(self.log_drawer)
        layout.setStretchFactor(self.tabs, 1)

        self._restore_settings()
        self._start_device_watch()

    # ------------------------------------------------------------------ layout
    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(12)
        header.addWidget(label("Audio Filter Tools", "AppTitle"))
        header.addWidget(label(current_platform_label(), "Chip"))
        header.addStretch(1)
        self.device_pill = DevicePill()
        header.addWidget(self.device_pill)
        help_button = QPushButton("Help")
        help_button.clicked.connect(self.show_help)
        header.addWidget(help_button)
        return header

    def _build_sync_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(12)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.card_a = FolderCard("A", theme.ACCENT, "adb:/sdcard/Music, a local folder or a network share")
        self.card_b = FolderCard("B", theme.SIDE_B, "adb:/sdcard/Music, a local folder or a network share")
        self.swap_button = QPushButton("⇄")
        self.swap_button.setObjectName("Swap")
        self.swap_button.setToolTip("Swap Folder A and Folder B")
        self.swap_button.clicked.connect(self.swap_folders)
        cards.addWidget(self.card_a, 1)
        cards.addWidget(self.swap_button, 0, Qt.AlignVCenter)
        cards.addWidget(self.card_b, 1)
        layout.addLayout(cards)
        for card in (self.card_a, self.card_b):
            card.path_changed.connect(self.on_paths_changed)

        scan_row = QHBoxLayout()
        scan_row.setSpacing(14)
        self.scan_button = QPushButton("Scan differences")
        self.scan_button.setObjectName("Primary")
        self.scan_button.clicked.connect(self.start_scan)
        scan_row.addWidget(self.scan_button)
        self.mode_note = label("", "Muted")
        self.mode_note.setWordWrap(True)
        scan_row.addWidget(self.mode_note, 1)
        layout.addLayout(scan_row)

        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        self.tile_a = SummaryTile("a", theme.ACCENT, "only on A")
        self.tile_b = SummaryTile("b", theme.SIDE_B, "only on B")
        self.tile_diff = SummaryTile("diff", theme.DIFF, "on both, tags differ")
        self.tile_move = SummaryTile("move", theme.MOVE, "on B, in another folder")
        self.tile_changed = SummaryTile("changed", theme.DIFF, "same place, file differs")
        self.tile_same = SummaryTile("same", theme.TEXT, "on both · hidden", clickable=False)
        self.group_tiles = (self.tile_a, self.tile_move, self.tile_changed, self.tile_b, self.tile_diff)
        for tile in (self.tile_a, self.tile_move, self.tile_changed, self.tile_b, self.tile_diff, self.tile_same):
            tiles.addWidget(tile)
            tile.clicked.connect(self.toggle_group_filter)
        tiles.addStretch(1)
        compare_box = QVBoxLayout()
        compare_box.setSpacing(4)
        compare_box.addWidget(label("Compare", "Small"))
        self.compare_combo = QComboBox()
        for value, text, tip in COMPARE_MODES:
            self.compare_combo.addItem(text, value)
            self.compare_combo.setItemData(self.compare_combo.count() - 1, tip, Qt.ToolTipRole)
        self.compare_combo.setToolTip(
            "Tag info: songs on both sides are also compared by cover image and lyrics (other tags are ignored);\n"
            "the ones that differ are listed and their cover and lyrics can be synced to the other side.\n"
            "Names only: a song is the same when the artist + title in the file name match.\n"
            "Folder structure: make B a mirror of A (same sub-folders, same files at the same place)."
        )
        self.compare_combo.currentIndexChanged.connect(self.on_compare_mode_changed)
        compare_box.addWidget(self.compare_combo)
        tiles.addLayout(compare_box)
        layout.addLayout(tiles)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by artist, title or folder")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(240)
        self.search.setMaximumWidth(380)
        self.search.textChanged.connect(self.on_search_changed)
        actions.addWidget(self.search, 1)
        self.select_all = QCheckBox("Select all shown")
        self.select_all.clicked.connect(self.on_select_all)
        actions.addWidget(self.select_all)
        self.selected_label = label("", "Muted")
        actions.addWidget(self.selected_label)
        self.other_label = label("", "Muted")
        self.other_label.setToolTip("Covers, lyrics and other non-audio files are mirrored too; they are not listed")
        actions.addWidget(self.other_label)
        actions.addStretch(1)
        self.copy_to_b = QPushButton()
        self.copy_to_b.setObjectName("Primary")
        self.copy_to_b.clicked.connect(lambda: self.start_copy("a"))
        self.copy_to_a = QPushButton()
        self.copy_to_a.clicked.connect(lambda: self.start_copy("b"))
        self.delete_button = QPushButton("Delete…  ▾")
        self.delete_button.setObjectName("Danger")
        delete_menu = QMenu(self.delete_button)
        self.delete_a_action = delete_menu.addAction("")
        self.delete_a_action.triggered.connect(lambda: self.start_delete("a"))
        self.delete_b_action = delete_menu.addAction("")
        self.delete_b_action.triggered.connect(lambda: self.start_delete("b"))
        self.delete_button.setMenu(delete_menu)
        self.tags_to_b = QPushButton()
        self.tags_to_b.setToolTip("Copy the cover image and lyrics of the ticked A songs onto B")
        self.tags_to_b.clicked.connect(lambda: self.start_tag_sync("ab"))
        self.tags_to_a = QPushButton()
        self.tags_to_a.setToolTip("Copy the cover image and lyrics of the ticked B songs onto A")
        self.tags_to_a.clicked.connect(lambda: self.start_tag_sync("ba"))
        self.mirror_button = QPushButton()
        self.mirror_button.setObjectName("Primary")
        self.mirror_button.setToolTip("Make B the same as A: create folders, copy, move and replace the ticked songs, "
                                      "copy other files, delete ticked B-only songs")
        self.mirror_button.clicked.connect(self.start_mirror)
        for button in (self.copy_to_b, self.copy_to_a, self.delete_button, self.mirror_button):
            actions.addWidget(button)
        layout.addLayout(actions)

        self.model = SongTableModel()
        self.model.checks_changed.connect(self.refresh_actions)
        self.proxy = SongFilterProxy()
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setItemDelegateForColumn(COL_SIDE, SidePillDelegate(self.table))
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideMiddle)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setSortingEnabled(True)
        header = self.table.horizontalHeader()
        header.setSortIndicator(-1, Qt.AscendingOrder)  # keep scan order until a header is clicked
        self.proxy.sort(-1)
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setHighlightSections(False)
        header.setStretchLastSection(False)
        for column, mode, width in (
            (COL_CHECK, QHeaderView.Fixed, 38),
            (COL_SIDE, QHeaderView.Fixed, 110),
            (COL_ARTIST, QHeaderView.Stretch, 0),
            (COL_TITLE, QHeaderView.Stretch, 0),
            (COL_FOLDER, QHeaderView.Stretch, 0),
            (COL_STATUS, QHeaderView.Stretch, 0),
        ):
            header.setSectionResizeMode(column, mode)
            if width:
                header.resizeSection(column, width)
        self.table.setMinimumHeight(96)
        self.table.selectionModel().currentRowChanged.connect(self.on_current_row_changed)
        self.tag_panel = TagDiffPanel()
        self.tag_panel.setMinimumWidth(340)
        self.tag_panel.footer.addWidget(self.tags_to_b, 1)
        self.tag_panel.footer.addWidget(self.tags_to_a, 1)
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.table)
        self.splitter.addWidget(self.tag_panel)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        layout.addWidget(self.splitter, 1)
        return page

    def _build_merge_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(12)

        card = card_frame()
        box = QVBoxLayout(card)
        box.setContentsMargins(18, 14, 18, 14)
        box.setSpacing(10)
        box.addWidget(label("Merge up to five folders into one", "CardTitle"))
        note = label(
            "Songs from the other folders are copied into the folder you merge into, keeping their sub-folders. "
            "Songs it already has (same artist + title) are skipped, and a song found twice is copied once.",
            "Muted",
        )
        note.setWordWrap(True)
        box.addWidget(note)
        self.merge_rows: List[PathRow] = []
        for number in range(1, 6):
            row = PathRow(f"Folder {number}")
            row.edit.textChanged.connect(self.refresh_merge_targets)
            self.merge_rows.append(row)
            box.addWidget(row)
        target_row = QHBoxLayout()
        target_row.setSpacing(10)
        target_row.addWidget(QLabel("Merge into"))
        self.merge_target = QComboBox()
        target_row.addWidget(self.merge_target, 1)
        self.merge_button = QPushButton("Start merge")
        self.merge_button.setObjectName("Primary")
        self.merge_button.clicked.connect(self.start_merge)
        target_row.addWidget(self.merge_button)
        box.addLayout(target_row)
        layout.addWidget(card)

        self.merge_log = QPlainTextEdit()
        self.merge_log.setObjectName("TabLog")
        self.merge_log.setReadOnly(True)
        self.merge_log.setMinimumHeight(40)
        self.merge_log.setPlaceholderText("Merge progress appears here.")
        layout.addWidget(self.merge_log, 1)
        return page

    def _build_cleanup_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(12)

        card = card_frame()
        box = QVBoxLayout(card)
        box.setContentsMargins(18, 14, 18, 14)
        box.setSpacing(10)
        box.addWidget(label("Clean up one folder", "CardTitle"))
        steps = label(
            "• Deletes numbered copies such as <i>Song (1).opus</i><br>"
            "• Keeps one file per song (same artist + title) and deletes the other duplicates; "
            ".opus is kept first, then .flac, .mp3, .aac<br>"
            "• Removes leading track numbers by renaming: <i>01 Song.opus</i> → <i>Song.opus</i><br>"
            "You see how many files will be deleted and confirm before anything changes.",
            "Muted",
            rich=True,
        )
        steps.setWordWrap(True)
        box.addWidget(steps)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.cleanup_row = PathRow("Folder")
        row.addWidget(self.cleanup_row, 1)
        self.cleanup_button = QPushButton("Scan and clean up")
        self.cleanup_button.setObjectName("Danger")
        self.cleanup_button.clicked.connect(self.start_cleanup)
        row.addWidget(self.cleanup_button)
        box.addLayout(row)
        layout.addWidget(card)

        self.cleanup_log = QPlainTextEdit()
        self.cleanup_log.setObjectName("TabLog")
        self.cleanup_log.setReadOnly(True)
        self.cleanup_log.setMinimumHeight(40)
        self.cleanup_log.setPlaceholderText("Clean-up progress appears here.")
        layout.addWidget(self.cleanup_log, 1)
        return page

    # ------------------------------------------------------------------ settings
    def _restore_settings(self) -> None:
        settings = self.settings
        self.card_a.set_path(settings.value("sync/a", "", type=str))
        self.card_b.set_path(settings.value("sync/b", "", type=str))
        mode = settings.value("sync/mode", "names", type=str)
        mode = OLD_MODE_NAMES.get(mode, mode)
        index = self.compare_combo.findData(mode)
        self.compare_combo.setCurrentIndex(index if index >= 0 else 1)
        self.on_compare_mode_changed()
        sources = settings.value("merge/sources", [], type=list) or []
        for row, text in zip(self.merge_rows, sources):
            row.edit.setText(text)
        self.refresh_merge_targets()
        target = settings.value("merge/target", "", type=str)
        index = self.merge_target.findData(target)
        if index >= 0:
            self.merge_target.setCurrentIndex(index)
        self.cleanup_row.edit.setText(settings.value("cleanup/path", "", type=str))
        self.log_drawer.set_expanded(settings.value("log/expanded", True, type=bool))
        geometry = settings.value("window/geometry")
        if geometry is None or not self.restoreGeometry(geometry):
            self.apply_screen_size()
        self.clear_scan_results()

    def _save_settings(self) -> None:
        settings = self.settings
        settings.setValue("sync/a", self.card_a.path())
        settings.setValue("sync/b", self.card_b.path())
        settings.setValue("sync/mode", self.compare_mode())
        settings.setValue("merge/sources", [row.text() for row in self.merge_rows])
        settings.setValue("merge/target", self.merge_target.currentData() or "")
        settings.setValue("cleanup/path", self.cleanup_row.text())
        settings.setValue("log/expanded", self.log_drawer.view.isVisible())
        settings.setValue("window/geometry", self.saveGeometry())

    def apply_screen_size(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            self.resize(1500, 950)
            return
        rect = screen.availableGeometry()
        self.resize(min(int(rect.width() * 0.86), 1600), int(rect.height() * 0.88))
        self.move(rect.x() + (rect.width() - self.width()) // 2, rect.y() + (rect.height() - self.height()) // 2)

    # ------------------------------------------------------------------ logging / jobs
    def show_log(self, message: str, level: str = "info", tab_log: Optional[QPlainTextEdit] = None, persist: bool = True):
        if persist:
            LOGGER.log({"error": logging.ERROR, "warn": logging.WARNING}.get(level, logging.INFO), message)
        self.log_drawer.add(message, level)
        if tab_log is not None:
            tab_log.appendPlainText(message)

    def run_job(self, title, func, on_done, on_item=None, tab_log=None) -> None:
        control = JobControl()
        bridge = JobBridge()
        self._bridges = (self._bridges + [bridge])[-4:]
        self.job = SimpleNamespace(control=control, tab_log=tab_log)
        bridge.log.connect(lambda message, level: self.show_log(message, level, tab_log, persist=False))
        bridge.phase.connect(self.progress.set_phase)
        bridge.progress.connect(lambda done, total: self.progress.set_progress(done, total))
        if on_item:
            bridge.item.connect(on_item)
        bridge.finished.connect(lambda result: self._job_finished(on_done, result))
        bridge.failed.connect(self._job_failed)
        bridge.cancelled.connect(self._job_cancelled)
        self.retry_action = None
        self.progress.start(title)
        self.set_busy(True)
        start_job(func, bridge, control)

    def _end_job(self) -> None:
        self.job = None
        for number, row in enumerate(self.model.rows):
            if row.state in ("waiting", "running"):  # never reached: back to plain pending
                self.model.set_state(number, "", "")
        self.set_busy(False)

    def _job_finished(self, on_done, result) -> None:
        tab_log = self.job.tab_log if self.job else None
        self._end_job()
        try:
            on_done(result)
        except Exception as exc:  # a bug in a result handler must not kill the window
            LOGGER.exception("Handling job result failed")
            self.show_log(f"Internal error: {exc}", "error", tab_log, persist=False)

    def _job_failed(self, exc) -> None:
        tab_log = self.job.tab_log if self.job else None
        self._end_job()
        self.progress.finish(f"Stopped: {short_reason(str(exc))}")
        self.show_log(f"ERROR: {exc}", "error", tab_log, persist=False)
        QMessageBox.critical(self, "Could not finish", f"{exc}\n\nSee logs/debug.log for details.")

    def _job_cancelled(self) -> None:
        tab_log = self.job.tab_log if self.job else None
        self._end_job()
        self.progress.finish("Cancelled")
        self.show_log("Cancelled.", "warn", tab_log)

    def toggle_pause(self) -> None:
        if not self.job:
            return
        control = self.job.control
        if control.paused:
            control.resume()
            self.progress.set_paused(False)
            self.show_log("Resumed.")
        else:
            control.pause()
            self.progress.set_paused(True)
            self.show_log("Paused after the current file.", "warn")

    def cancel_job(self) -> None:
        if not self.job:
            return
        self.job.control.cancel()
        self.progress.cancel.setEnabled(False)
        self.progress.pause.setEnabled(False)
        self.progress.detail.setText("Cancelling after the current file…")

    def retry_failed(self) -> None:
        action, self.retry_action = self.retry_action, None
        if action and not self.job:
            action()

    def set_busy(self, busy: bool) -> None:
        for widget in (
            self.scan_button,
            self.compare_combo,
            self.swap_button,
            self.merge_button,
            self.merge_target,
            self.cleanup_button,
            self.cleanup_row,
            *self.merge_rows,
        ):
            widget.setEnabled(not busy)
        self.card_a.set_editable(not busy)
        self.card_b.set_editable(not busy)
        self.refresh_actions()

    # ------------------------------------------------------------------ Song Sync: scanning
    def compare_mode(self) -> str:
        return self.compare_combo.currentData() or "names"

    def on_compare_mode_changed(self) -> None:
        self.mode_note.setText(MODE_NOTES[self.compare_mode()])
        if self.scan is None:
            self.clear_scan_results()  # shows the tiles and buttons of the new mode
        elif self.scan.mode != self.compare_mode():
            self.clear_scan_results()
            self.show_log("Compare mode changed: scan again to see the new result.", "warn", persist=False)

    def on_paths_changed(self) -> None:
        if self.scan and not self.job:
            self.clear_scan_results()

    def swap_folders(self) -> None:
        a_path, b_path = self.card_a.path(), self.card_b.path()
        self.card_a.set_path(b_path)
        self.card_b.set_path(a_path)
        self.clear_scan_results()

    def clear_scan_results(self) -> None:
        self.scan = None
        self.model.clear()
        self.proxy.set_group(None)
        for tile in (*self.group_tiles, self.tile_same):
            tile.set_value(None)
            tile.set_selected(False)
        tags = self.compare_mode() == "tags"
        folders = self.compare_mode() == "folders"
        self.tile_diff.setVisible(tags)
        self.tile_move.setVisible(folders)
        self.tile_changed.setVisible(folders)
        for button in (self.copy_to_b, self.copy_to_a, self.delete_button):
            button.setVisible(not folders)
        self.mirror_button.setVisible(folders)
        self.other_label.setText("")
        self.tile_a.caption.setText("only on A · copy to B" if folders else "only on A")
        self.tile_b.caption.setText("only on B · not in A" if folders else "only on B")
        self.tile_same.caption.setText(
            "same tags on both · hidden" if tags else "same place · hidden" if folders else "on both · hidden"
        )
        self.tags_to_b.setVisible(tags)
        self.tags_to_a.setVisible(tags)
        self.tag_panel.setVisible(tags)
        self.tag_panel.clear()
        self.card_a.clear_results()
        self.card_b.clear_results()
        self.refresh_actions()

    def start_scan(self) -> None:
        a_uri, b_uri = self.card_a.path(), self.card_b.path()
        if not a_uri or not b_uri:
            QMessageBox.information(self, "Choose folders", "Choose both Folder A and Folder B first.")
            return
        mode = self.compare_mode()
        self.clear_scan_results()
        self.card_a.refresh_location(resolve=True)
        self.card_b.refresh_location(resolve=True)
        LOGGER.info("Scan Differences clicked: A=%s, B=%s, mode=%s", a_uri, b_uri, mode)
        if mode == "folders":
            self.run_job("Scanning", lambda ctx: self._scan_folders_job(ctx, a_uri, b_uri), self._scan_finished)
            return

        def job(ctx):
            result = ScanResult(mode=mode)
            for side, uri in (("a", a_uri), ("b", b_uri)):
                letter = side.upper()
                ctx.phase(f"Scanning folder {letter}")
                ctx.progress(0, 0)
                ctx.log(f"Scanning folder {letter}: {uri}")
                started = time.monotonic()
                storage, records = scan_storage(uri, ctx.ui)
                seconds = time.monotonic() - started
                ctx.check()
                write_error = None
                try:
                    storage.check_writable()
                except StorageError as exc:
                    write_error = str(exc)
                    ctx.log(f"Folder {letter} is read-only: {write_error.splitlines()[0]}", "warn")
                setattr(result, f"{side}_storage", storage)
                setattr(result, f"{side}_records", records)
                setattr(result, f"{side}_seconds", seconds)
                setattr(result, f"{side}_write_error", write_error)
            ctx.phase("Comparing")
            result.a_only, result.b_only = diff_records(result.a_records, result.b_records)
            groups = matched_groups(result.a_records, result.b_records)
            if mode == "tags" and groups:
                current = {"side": None}

                def tag_progress(side: str, done: int, total: int) -> None:
                    if current["side"] != side:
                        current["side"] = side
                        ctx.phase(f"Reading tags on {side}")
                        ctx.log(f"Reading the tags of {total:,} songs on {side}")
                    ctx.progress(done, total)

                result.differences, result.same = compare_tags(
                    groups, result.a_storage, result.b_storage, tag_progress, ctx.control
                )
            else:
                result.same = len(groups)
            return result

        self.run_job("Scanning", job, self._scan_finished)

    @staticmethod
    def _scan_folders_job(ctx, a_uri: str, b_uri: str) -> ScanResult:
        """Folder structure mode: list every file and folder of both sides and plan the mirror."""
        result = ScanResult(mode="folders")
        trees = {}
        for side, uri in (("a", a_uri), ("b", b_uri)):
            letter = side.upper()
            ctx.phase(f"Scanning folder {letter}")
            ctx.progress(0, 0)
            ctx.log(f"Scanning folder {letter} (all files and folders): {uri}")
            started = time.monotonic()
            tree = mirror.scan_tree(uri, ctx.ui)
            ctx.check()
            write_error = None
            try:
                tree.storage.check_writable()
            except StorageError as exc:
                write_error = str(exc)
                ctx.log(f"Folder {letter} is read-only: {write_error.splitlines()[0]}", "warn")
            trees[side] = tree
            setattr(result, f"{side}_storage", tree.storage)
            setattr(result, f"{side}_records", tree.records)
            setattr(result, f"{side}_seconds", time.monotonic() - started)
            setattr(result, f"{side}_write_error", write_error)
        problem = mirror.nested_error(result.a_storage, result.b_storage)
        if problem:
            raise StorageError(problem)
        ctx.phase("Comparing folder structure")
        plan = mirror.plan_mirror(trees["a"], trees["b"])
        result.plan = plan
        result.a_only = [record for record, _ in plan.copies]
        result.b_only = plan.b_only
        result.same = plan.same
        result.other_files = list(plan.others)
        result.new_dirs = list(plan.new_dirs)
        return result

    def _scan_finished(self, result: ScanResult) -> None:
        if result.mode == "folders":
            self._folders_scan_finished(result)
            return
        self.scan = result
        self.card_a.set_results(len(result.a_records), result.a_seconds, result.a_write_error)
        self.card_b.set_results(len(result.b_records), result.b_seconds, result.b_write_error)
        self.tile_a.set_value(len(result.a_only))
        self.tile_b.set_value(len(result.b_only))
        self.tile_diff.set_value(len(result.differences))
        self.tile_same.set_value(result.same)
        rows = [SongRow("a", record) for record in result.a_only]
        rows += [SongRow("b", record) for record in result.b_only]
        rows += [
            SongRow(
                "diff",
                diff.a_record,
                other=diff.b_record,
                checked=diff.rows != [],  # unreadable tags cannot be synced
                checkable=diff.rows != [],
                state="differs",
                status=diff.detail,
                tooltip=f"{diff.detail}\nA: {diff.a_record.path}\nB: {diff.b_record.path}",
                difference=diff,
            )
            for diff in result.differences
        ]
        self.model.set_rows(rows)
        summary = (
            f"Scan complete: {len(result.a_only):,} only on A, {len(result.b_only):,} only on B, "
            f"{result.same:,} the same on both"
        )
        if result.mode == "tags":
            summary += f", {len(result.differences):,} with different tags"
        self.progress.finish(summary)
        self.show_log(summary, "ok")
        if result.mode == "tags" and result.differences:
            self.remind_tag_differences(result.differences)

    def _folders_scan_finished(self, result: ScanResult) -> None:
        self.scan = result
        plan = result.plan
        self.card_a.set_results(len(result.a_records), result.a_seconds, result.a_write_error)
        self.card_b.set_results(len(result.b_records), result.b_seconds, result.b_write_error)
        self.tile_a.set_value(len(plan.copies))
        self.tile_move.set_value(len(plan.moves))
        self.tile_changed.set_value(len(plan.changes))
        self.tile_b.set_value(len(plan.b_only))
        self.tile_same.set_value(plan.same)
        rows = [SongRow("a", record, payload=target, status="Copy to B", tooltip=f"A: {record.path}\nTo B: {target}")
                for record, target in plan.copies]
        rows += [
            SongRow(
                "move",
                move.record,
                other=move.source,
                folder=f"{move.record.relative_folder or '(top)'}  →  {mirror_folder(move.target) or '(top)'}",
                status="Move on B",
                tooltip=f"Now on B: {move.record.relative_path}\nMove to: {move.target}",
                payload=move,
            )
            for move in plan.moves
        ]
        rows += [
            SongRow(
                "changed",
                change.record,
                other=change.source,
                status=f"A {size_text(change.a_size)} · B {size_text(change.b_size)}",
                tooltip=f"Replace B with A\nA: {change.source.path}\nB: {change.record.path}",
                payload=change,
            )
            for change in plan.changes
        ]
        # Deleting is never the default: B-only songs are only deleted when ticked.
        rows += [SongRow("b", record, checked=False, status="Not in A") for record in plan.b_only]
        self.model.set_rows(rows)
        self.other_label.setText(self._other_files_text())
        summary = (
            f"Scan complete: {len(plan.copies):,} to copy, {len(plan.moves):,} in another folder on B, "
            f"{len(plan.changes):,} changed, {len(plan.b_only):,} only on B, {plan.same:,} already in place; "
            f"other files: {plan.other_copies:,} to copy, {plan.other_updates:,} to update; "
            f"{len(plan.new_dirs):,} folders to create"
        )
        if plan.b_only_others:
            summary += f"; {plan.b_only_others:,} other files only on B are left alone"
        self.progress.finish(
            f"Scan complete: {len(plan.copies):,} to copy, {len(plan.moves):,} to move, {len(plan.changes):,} changed, "
            f"{len(plan.b_only):,} only on B, {plan.same:,} in place (details in the log)"
        )
        self.show_log(summary, "ok")

    def _other_files_text(self) -> str:
        scan = self.scan
        if not scan or scan.mode != "folders":
            return ""
        parts = []
        if scan.other_files:
            parts.append(f"+ {len(scan.other_files):,} other files")
        if scan.new_dirs:
            parts.append(f"{len(scan.new_dirs):,} new folders")
        return " · ".join(parts)

    def remind_tag_differences(self, differences) -> None:
        counts = Counter(label for diff in differences for label in diff.labels)
        unreadable = sum(1 for diff in differences if not diff.rows)
        lines = [f"• {name}: {count:,} {'song' if count == 1 else 'songs'}" for name, count in counts.most_common()]
        if unreadable:
            lines.append(f"• Tags unreadable: {unreadable:,} {'song' if unreadable == 1 else 'songs'}")
        self.show_log(
            "Tag differences: " + ", ".join(f"{name} {count:,}" for name, count in counts.most_common()),
            "warn",
        )
        if self.proxy.group != "diff":
            self.toggle_group_filter("diff")
        if self.table.model().rowCount():
            self.table.selectRow(0)
        QMessageBox.information(
            self,
            "Cover or lyrics differ",
            f"{songs(len(differences))} {'exists' if len(differences) == 1 else 'exist'} on both sides "
            "but the cover image or lyrics are not the same.\n\n"
            "What differs:\n" + "\n".join(lines) + "\n\n"
            "Select a song in the list to see its A and B values side by side. "
            "To make them the same, tick the songs and click \"Sync tags A → B\" or \"Sync tags B → A\".",
        )

    def on_current_row_changed(self, current, _previous=None) -> None:
        if not current.isValid():
            self.tag_panel.clear()
            return
        row = self.model.rows[self.proxy.mapToSource(current).row()]
        if row.group == "diff":
            self.tag_panel.show_row(row)
        else:
            self.tag_panel.clear()

    # ------------------------------------------------------------------ Song Sync: table & actions
    def toggle_group_filter(self, group: str) -> None:
        group = None if self.proxy.group == group else group
        self.proxy.set_group(group)
        for tile in self.group_tiles:
            tile.set_selected(tile.group == group)
        self.refresh_actions()

    def on_search_changed(self, text: str) -> None:
        self.proxy.set_text(text)
        self.refresh_actions()

    def visible_rows(self) -> List[int]:
        return [self.proxy.mapToSource(self.proxy.index(i, 0)).row() for i in range(self.proxy.rowCount())]

    def on_select_all(self, checked: bool) -> None:
        self.model.set_checked(self.visible_rows(), checked)

    def pending_rows(self, group: str) -> List[int]:
        return [number for number, row in enumerate(self.model.rows) if row.group == group and row.pending]

    def refresh_actions(self) -> None:
        rows = self.model.rows
        a_pending = sum(1 for row in rows if row.group == "a" and row.pending)
        b_pending = sum(1 for row in rows if row.group == "b" and row.pending)
        tag_pending = sum(1 for row in rows if row.group == "diff" and row.pending)
        checkable = sum(1 for row in rows if row.checkable)
        selected = sum(1 for row in rows if row.checkable and row.checked)
        ready = self.scan is not None and self.job is None
        self.copy_to_b.setText(f"Copy {a_pending:,} to B  →")
        self.copy_to_a.setText(f"←  Copy {b_pending:,} to A")
        self.copy_to_b.setEnabled(ready and a_pending > 0)
        self.copy_to_a.setEnabled(ready and b_pending > 0)
        self.tags_to_b.setText(f"Sync tags A → B ({tag_pending:,})")
        self.tags_to_a.setText(f"Sync tags B → A ({tag_pending:,})")
        self.tags_to_b.setEnabled(ready and tag_pending > 0)
        self.tags_to_a.setEnabled(ready and tag_pending > 0)
        self.delete_a_action.setText(f"Delete {a_pending:,} selected A-only songs from A…")
        self.delete_b_action.setText(f"Delete {b_pending:,} selected B-only songs from B…")
        self.delete_a_action.setEnabled(a_pending > 0)
        self.delete_b_action.setEnabled(b_pending > 0)
        self.delete_button.setEnabled(ready and (a_pending > 0 or b_pending > 0))
        mirror_rows = sum(1 for row in rows if row.pending)
        mirror_extra = len(self.scan.other_files) + len(self.scan.new_dirs) if self.scan and self.scan.mode == "folders" else 0
        self.mirror_button.setText(f"Mirror {mirror_rows:,} to B  →" if mirror_rows or not mirror_extra else "Mirror to B  →")
        self.mirror_button.setEnabled(ready and (mirror_rows > 0 or mirror_extra > 0))
        self.selected_label.setText(f"{selected:,} of {checkable:,} selected" if checkable else "")
        visible = [self.model.rows[n] for n in self.visible_rows()] if rows else []
        visible_checkable = [row for row in visible if row.checkable]
        self.select_all.setEnabled(bool(visible_checkable) and self.job is None)
        self.select_all.setChecked(bool(visible_checkable) and all(row.checked for row in visible_checkable))

    def confirm(self, title: str, message: str, danger: bool = False) -> bool:
        box = QMessageBox(QMessageBox.Warning if danger else QMessageBox.Question, title, message, parent=self)
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        box.setDefaultButton(QMessageBox.No if danger else QMessageBox.Yes)
        return box.exec_() == QMessageBox.Yes

    def start_copy(self, group: str) -> None:
        rows = self.pending_rows(group)
        if not rows or not self.scan:
            return
        direction = "A to B" if group == "a" else "B to A"
        if self.confirm("Copy songs", f"Copy {songs(len(rows))} from {direction}?"):
            self._run_row_job(group, rows, "copy")

    def start_delete(self, group: str) -> None:
        rows = self.pending_rows(group)
        if not rows or not self.scan:
            return
        side = group.upper()
        message = f"Delete {songs(len(rows))} from {side}? They exist only on {side}.\n\nThis cannot be undone."
        if self.confirm("Delete songs", message, danger=True):
            self._run_row_job(group, rows, "delete")

    def start_tag_sync(self, direction: str) -> None:
        rows = self.pending_rows("diff")
        if not rows or not self.scan:
            return
        source, target = ("A", "B") if direction == "ab" else ("B", "A")
        message = (
            f"Copy the cover and lyrics of {songs(len(rows))} from {source} to {target}?\n\n"
            f"The cover image and lyrics on {target} will be replaced by the ones on {source}. "
            "Title, artist, album and the other tags, and the audio, are not changed."
        )
        if self.confirm("Sync tags", message):
            self._run_row_job("diff", rows, "tags_" + direction)

    def _run_row_job(self, group: str, row_numbers: List[int], kind: str) -> None:
        scan = self.scan
        copying = kind == "copy"
        tagging = kind.startswith("tags_")
        source = scan.a_storage if group == "a" else scan.b_storage
        target = scan.b_storage if group == "a" else scan.a_storage
        if tagging:
            source, target = (scan.a_storage, scan.b_storage) if kind == "tags_ab" else (scan.b_storage, scan.a_storage)
        records = [self.model.rows[number].record for number in row_numbers]
        for number in row_numbers:
            self.model.set_state(number, "waiting", "Waiting")
        total = len(records)
        counts = {"done": 0, "failed": 0}
        if tagging:
            running_text, done_text = "Syncing tags…", "✓ Tags synced " + ("A → B" if kind == "tags_ab" else "B → A")
        elif copying:
            running_text, done_text = "Copying…", "✓ Copied"
        else:
            running_text, done_text = "Deleting…", "✓ Deleted"

        def on_item(record, state: str, error: str) -> None:
            number = self.model.find(group, record.path)
            if number is None:
                return
            if state == "running":
                self.model.set_state(number, "running", running_text)
                return
            if state == "done":
                counts["done"] += 1
                self.model.set_state(number, "done", done_text)
                if tagging:
                    self._mark_tags_synced(number, kind == "tags_ab")
            else:
                counts["failed"] += 1
                self.model.set_state(number, "failed", f"✕ {short_reason(error)}", error)
            self.progress.set_progress(counts["done"] + counts["failed"], total, counts["failed"])

        def report(ctx):
            return lambda message: ctx.log(message, "error" if " FAILED " in message else "info")

        if tagging:
            title = "Syncing tags A → B" if kind == "tags_ab" else "Syncing tags B → A"
            rows_by_path = {self.model.rows[number].record.path: self.model.rows[number] for number in row_numbers}

            def pair_for(record):
                row = rows_by_path[record.path]
                return (row.record, row.other) if kind == "tags_ab" else (row.other, row.record)

            func = lambda ctx: sync_tag_records(  # noqa: E731
                records, pair_for, source, target, report(ctx), ctx.control, ctx.item
            )
        elif copying:
            title = "Copying A → B" if group == "a" else "Copying B → A"
            func = lambda ctx: sync_records(records, source, target, report(ctx), ctx.control, ctx.item)  # noqa: E731
        else:
            title = f"Deleting from {group.upper()}"
            func = lambda ctx: delete_records(records, source, report(ctx), ctx.control, ctx.item)  # noqa: E731

        def on_done(result) -> None:
            summary = result.summary("Tagged" if tagging else "Copied" if copying else "Deleted")
            self.show_log(summary, "warn" if result.failed else "ok", persist=False)
            failed_rows = [number for number in row_numbers if self.model.rows[number].state == "failed"]
            if failed_rows:
                self.retry_action = lambda: self._run_row_job(group, failed_rows, kind)
            self.progress.finish(summary, len(failed_rows), can_retry=bool(failed_rows))
            self.refresh_actions()

        self.run_job(title, func, on_done, on_item=on_item)
        self.progress.set_progress(0, total)

    def start_mirror(self) -> None:
        scan = self.scan
        if not scan or scan.mode != "folders" or self.job:
            return
        if scan.b_write_error:
            QMessageBox.warning(self, "Folder B is read-only", scan.b_write_error)
            return
        rows = [number for number, row in enumerate(self.model.rows) if row.pending]
        count = Counter(self.model.rows[number].group for number in rows)
        updates = sum(1 for item in scan.other_files if item.update)
        lines = [
            text
            for value, text in (
                (count["a"], f"• copy {songs(count['a'])} from A"),
                (count["move"], f"• move {songs(count['move'])} to the same folder as on A"),
                (count["changed"], f"• replace {songs(count['changed'])} with A's version (different file size)"),
                (len(scan.other_files) - updates,
                 f"• copy {plural(len(scan.other_files) - updates, 'other file')} (covers, lyrics, …)"),
                (updates, f"• update {plural(updates, 'other file')} (different from A)"),
                (len(scan.new_dirs), f"• create {plural(len(scan.new_dirs), 'folder')}"),
                (count["b"], f"• DELETE {songs(count['b'])} not in A (cannot be undone)"),
            )
            if value
        ]
        if not lines:
            return
        message = "Make Folder B the same as Folder A?\n\nOn B this will:\n" + "\n".join(lines) + "\n\nFolder A is not changed."
        if self.confirm("Mirror A → B", message, danger=bool(count["b"])):
            self._run_mirror(rows, list(scan.other_files), list(scan.new_dirs))

    def _run_mirror(self, row_numbers: List[int], others: list, new_dirs: list) -> None:
        scan = self.scan
        plan = scan.plan
        groups = {group: [self.model.rows[n] for n in row_numbers if self.model.rows[n].group == group]
                  for group in ("a", "move", "changed", "b")}
        tasks = mirror.build_tasks(
            plan,
            moves=[row.payload for row in groups["move"]],
            copies=[(row.record, row.payload) for row in groups["a"]],
            changes=[row.payload for row in groups["changed"]],
            deletes=[row.record for row in groups["b"]],
            others=others,
        )
        for number in row_numbers:
            self.model.set_state(number, "waiting", "Waiting")
        running = {"copy": "Copying…", "move": "Moving…", "replace": "Replacing…", "delete": "Deleting…"}
        finished = {"copy": "✓ Copied", "move": "✓ Moved", "replace": "✓ Replaced", "delete": "✓ Deleted"}

        def on_item(task, state: str, error: str) -> None:
            number = self.model.find(task.group, task.record.path)
            if number is None:
                return
            if state == "running":
                self.model.set_state(number, "running", running[task.kind])
            elif state == "done":
                self.model.set_state(number, "done", finished[task.kind])
            else:
                self.model.set_state(number, "failed", f"✕ {short_reason(error)}", error)

        def job(ctx):
            ctx.phase("Mirroring A → B")
            return mirror.run_mirror(
                tasks, new_dirs, plan.a_dir_keys, scan.a_storage, scan.b_storage,
                ctx.log, ctx.control, ctx.item, ctx.progress,
            )

        def on_done(result) -> None:
            if result.folders_created:
                scan.new_dirs = []
            done_others = {task.source_path for task in result.completed if task.kind == "other"}
            scan.other_files = [item for item in scan.other_files if item.entry.path not in done_others]
            summary = result.summary()
            self.other_label.setText(self._other_files_text())
            self.show_log(summary, "warn" if result.failed else "ok", persist=False)
            failed_rows = [number for number in row_numbers if self.model.rows[number].state == "failed"]
            failed_others = [item for item in others if item.entry.path not in done_others]
            if result.failed:
                self.retry_action = lambda: self._run_mirror(failed_rows, failed_others, scan.new_dirs)
            self.progress.finish(summary, len(result.failed), can_retry=bool(result.failed))
            self.refresh_actions()

        self.run_job("Mirroring A → B", job, on_done, on_item=on_item)
        self.progress.set_progress(0, len(tasks))

    def _mark_tags_synced(self, number: int, a_to_b: bool) -> None:
        """After a tag sync both sides hold the source's values: show that in the side-by-side panel."""
        row = self.model.rows[number]
        if row.difference is None:
            return
        for item in row.difference.rows:
            if a_to_b:
                item.b_text = item.a_text
            else:
                item.a_text = item.b_text
            item.differs = False
        row.difference.detail = row.status
        current = self.table.currentIndex()
        if current.isValid() and self.proxy.mapToSource(current).row() == number:
            self.tag_panel.show_row(row)

    # ------------------------------------------------------------------ Merge
    def refresh_merge_targets(self) -> None:
        current = self.merge_target.currentData()
        self.merge_target.blockSignals(True)
        self.merge_target.clear()
        for number, row in enumerate(self.merge_rows, start=1):
            if row.text():
                self.merge_target.addItem(f"Folder {number}: {row.text()}", row.text())
        index = self.merge_target.findData(current)
        self.merge_target.setCurrentIndex(index if index >= 0 else 0)
        self.merge_target.blockSignals(False)

    def start_merge(self) -> None:
        sources: List[str] = []
        for row in self.merge_rows:
            if row.text() and row.text() not in sources:
                sources.append(row.text())
        if len(sources) < 2:
            QMessageBox.information(
                self,
                "Two folders needed",
                "Fill in at least two folders to merge.\n\nTo clean up a single folder, use the Clean up folder tab.",
            )
            return
        target_uri = self.merge_target.currentData()
        log = self.merge_log
        log.clear()

        def scan_job(ctx):
            ctx.phase("Scanning the folder to merge into")
            ctx.log(f"Merge into: {target_uri}")
            target_storage, target_records = scan_storage(target_uri, ctx.ui)
            existing = {record.key for record in target_records if record.key[1]}
            ctx.log(f"It already has {len(target_records):,} files ({len(existing):,} different songs).")
            storages, records = {}, []
            for uri in sources:
                if uri == target_uri:
                    continue
                ctx.check()
                ctx.phase(f"Scanning {uri}")
                storage, found = scan_storage(uri, ctx.ui)
                storages[uri] = storage
                records.extend(found)
                ctx.log(f"Found {len(found):,} songs in {uri}")
            return target_storage, existing, storages, records

        def on_scanned(result) -> None:
            target_storage, existing, storages, records = result
            if not records:
                self.progress.finish("Nothing to merge: no songs in the other folders")
                return
            new_keys = {record.key for record in records if record.key[1] and record.key not in existing}
            if not self.confirm(
                "Merge folders",
                f"Merge into {target_uri}?\n\n{len(records):,} songs were found in the other folders. "
                f"{len(new_keys):,} of them are new and will be copied; the rest are skipped.",
            ):
                self.progress.finish("Merge not started")
                self.show_log("Merge not started.", "warn", log)
                return
            total = len(records)

            def merge_job(ctx):
                ctx.phase(f"Merging into {target_uri}")
                seen = {"count": 0}

                def on_record(action: str, record, error: str) -> None:
                    seen["count"] += 1
                    if action == "merged":
                        ctx.log(f"MERGED | {record.root_uri} | {record.relative_path}")
                    elif action == "failed":
                        ctx.log(f"FAILED | {record.root_uri} | {record.relative_path} | {error}", "error")
                    else:
                        ctx.ui(f"SKIPPED duplicate | {record.root_uri} | {record.relative_path}")
                    ctx.progress(seen["count"], total)

                return merge_records(records, storages, target_storage, existing, on_record, ctx.control)

            def on_merged(merge_result) -> None:
                summary = f"Merge finished: {merge_result.summary()}"
                self.show_log(summary, "warn" if merge_result.failed else "ok", log)
                self.progress.finish(summary, len(merge_result.failed))

            self.run_job("Merging", merge_job, on_merged, tab_log=log)

        self.run_job("Scanning folders", scan_job, on_scanned, tab_log=log)

    # ------------------------------------------------------------------ Clean up
    def start_cleanup(self) -> None:
        uri = self.cleanup_row.text()
        if not uri:
            QMessageBox.information(self, "Choose a folder", "Choose the folder to clean up first.")
            return
        log = self.cleanup_log
        log.clear()

        def scan_job(ctx):
            ctx.phase(f"Scanning {uri}")
            ctx.log(f"Clean up: {uri}")
            return scan_storage(uri, ctx.ui)

        def on_scanned(result) -> None:
            storage, records = result
            if not records:
                self.progress.finish("No audio files found")
                self.show_log("No audio files found in the folder.", "warn", log)
                return
            numbered = [record for record in records if NUMBERED_COPY_RE.search(record.stem)]
            remaining = [record for record in records if not NUMBERED_COPY_RE.search(record.stem)]
            duplicates = sum(len(group) - 1 for group in duplicate_groups(remaining).values())
            if not self.confirm(
                "Clean up folder",
                f"Clean up {uri}? It has {len(records):,} audio files.\n\n"
                f"• {len(numbered):,} numbered copies will be deleted\n"
                f"• {duplicates:,} duplicate files will be deleted (one file of each song is kept)\n"
                "• leading track numbers will be removed by renaming\n\nThis cannot be undone.",
                danger=True,
            ):
                self.progress.finish("Clean-up not started")
                self.show_log("Clean-up not started.", "warn", log)
                return

            def cleanup_job(ctx):
                ctx.phase(f"Cleaning up {uri}")
                return cleanup_internal_duplicates(
                    records,
                    storage,
                    lambda message: ctx.log(message, "error" if message.startswith("FAILED") else "info"),
                    ctx.control,
                    ctx.progress,
                )

            def on_cleaned(cleanup_result) -> None:
                summary = f"Clean-up finished: {cleanup_result.summary()}"
                self.show_log(summary, "warn" if cleanup_result.failed else "ok", log)
                self.progress.finish(summary, cleanup_result.failed)

            self.run_job("Cleaning up", cleanup_job, on_cleaned, tab_log=log)

        self.run_job("Scanning folder", scan_job, on_scanned, tab_log=log)

    # ------------------------------------------------------------------ phone indicator
    def _start_device_watch(self) -> None:
        self._device_busy = False
        self.device_bridge = DeviceBridge()
        self.device_bridge.result.connect(self._device_result)
        self.device_timer = QTimer(self)
        self.device_timer.setInterval(8000)
        self.device_timer.timeout.connect(self.poll_device)
        self.device_timer.start()
        QTimer.singleShot(300, self.poll_device)

    def poll_device(self) -> None:
        if self._device_busy:
            return
        if not shutil.which("adb"):
            self.device_pill.set_state("off", "adb not found")
            self.device_timer.stop()
            return
        self._device_busy = True
        threading.Thread(target=self._device_worker, name="aft-adb-devices", daemon=True).start()

    def _device_worker(self) -> None:
        try:
            output = subprocess.run(["adb", "devices"], capture_output=True, text=True, timeout=5).stdout
        except Exception:
            self.device_bridge.result.emit("off", "adb is not responding")
            return
        devices = [line.split("\t")[:2] for line in output.splitlines()[1:] if "\t" in line]
        if not devices:
            self.device_bridge.result.emit("off", "No phone connected")
            return
        serial, state = devices[0]
        more = f" (+{len(devices) - 1} more)" if len(devices) > 1 else ""
        if state == "device":
            self.device_bridge.result.emit("ok", f"ADB · {serial} connected{more}")
        elif state == "unauthorized":
            self.device_bridge.result.emit("warn", f"ADB · {serial}: allow USB debugging on the phone")
        else:
            self.device_bridge.result.emit("warn", f"ADB · {serial} {state}{more}")

    def _device_result(self, kind: str, text: str) -> None:
        self._device_busy = False
        self.device_pill.set_state(kind, text)

    # ------------------------------------------------------------------ misc
    def open_log_file(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(LOG_DIR / "debug.log")))

    def show_help(self) -> None:
        help_text = """
Audio Filter Tools

Paths
- Local folders, network shares (\\\\server\\share or a mapped drive such as Y:/Music) and phone folders
  through ADB, such as adb:/sdcard/Music or adb:SERIAL:/sdcard/Music.
- Audio formats: .mp3, .flac, .opus, .aac.
- The folders you used last time are remembered.

Song Sync
1. Fill in Folder A and Folder B (⇄ swaps them) and choose how to Compare:
   - Names only: songs match when the artist + title in the file name are the same.
   - Tag info: songs on both sides are also compared by their embedded cover image and
     lyrics; title, artist, album and other tags are ignored. Songs whose cover or lyrics
     differ are listed as "Tags differ" with what is different; click one to see its
     A and B values side by side. "Sync tags A → B" / "Sync tags B → A" (under that
     panel) copies the cover and lyrics of the ticked songs across. This reads every matched song's
     tags, so the scan is slower, especially from a phone.
   - Folder structure: make B a mirror of A. A is the master and is never changed.
     After "Mirror to B" B has every sub-folder of A (empty ones too) and every file of A
     at the same place: songs missing on B are copied, songs B has in another folder
     ("Wrong place": same song, format and size) are moved there on B, songs at the same
     place with a different file size ("Changed") are replaced by A's file, and covers,
     lyrics and other non-audio files are copied or updated too (they are not listed).
     Songs only on B are listed unticked and deleted only when you tick them; other
     files only on B are left alone. Folders left empty on B are removed.
     Upper/lower case in paths is ignored, and hidden folders are skipped.
2. Click Scan differences. The cards show the song count and whether each side is
   writable; the tiles show how many songs are only on A, only on B, or differ.
   Click a tile to show only those songs.
3. Untick songs you do not want, or filter by artist, title or folder.
4. Click "Copy N to B →" or "← Copy N to A". Delete… removes the selected songs that
   exist on one side only, after you confirm. In Folder structure mode click
   "Mirror N to B →" instead; it lists what it will do and asks first.
5. The Status column shows each song's result. If some fail, the reason is shown in
   the row (hover for details) and "Retry failed" runs them again.
   Pause and Cancel stop after the current file; the window stays usable.

Merge folders
- Fill in two to five folders and choose the one to merge into. Songs from the others are
  copied into it, keeping sub-folders; songs it already has are skipped.

Clean up folder
- Deletes numbered copies such as "Song (1).opus", keeps one file per song (.opus first),
  and removes leading track numbers by renaming. You confirm the counts first.

Log
- The log at the bottom can be collapsed and filtered to errors only.
  The full log is in logs/app.log and logs/debug.log.
""".strip()
        dialog = QDialog(self)
        dialog.setWindowTitle("Help")
        dialog.resize(860, 680)
        layout = QVBoxLayout(dialog)
        text_box = QTextEdit()
        text_box.setReadOnly(True)
        text_box.setPlainText(help_text)
        layout.addWidget(text_box, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)
        dialog.exec_()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self.job:
            if not self.confirm("Quit", "A job is still running. Stop it after the current file and quit?", danger=True):
                event.ignore()
                return
            self.job.control.cancel()
        self._save_settings()
        event.accept()


def _install_excepthook() -> None:
    """PyQt5 aborts the app on an unhandled exception in a slot; log and show it instead."""

    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        LOGGER.error("Unhandled exception:\n%s", text)
        app = QApplication.instance()
        if app is not None:
            QMessageBox.critical(None, "Unexpected error", f"{exc}\n\nSee logs/debug.log for details.")

    sys.excepthook = hook


def main() -> int:
    INSTALLED_DIR.mkdir(parents=True, exist_ok=True)
    setup_logging()
    LOGGER.info("Starting Audio Filter Tools")
    _install_excepthook()
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    if sys.platform.startswith("win"):
        app.setFont(QFont("Segoe UI"))
    app.setStyleSheet(theme.APP_QSS)
    window = MainWindow()
    window.show()
    return app.exec_()
