"""Music Filter page: move/convert every audio file of a folder into a 48 kHz Opus library.

The processing itself is ``filter_engine`` (merged from the MusicFilter project);
this page is its window: folders, options, progress, counters and a coloured log.
"""

from __future__ import annotations

import os
import queue
import threading
import time
from pathlib import Path

from PyQt5.QtCore import QSettings, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QColor, QDesktopServices, QFont, QTextCharFormat, QTextCursor
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QProgressBar,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import filter_engine as engine
from .config import UiConfig
from .widgets import LOG_MAX_LINES, ElidedLabel, monospace_font

ON_EXISTS = {
    "Skip (leave source in input)": "skip",
    'Keep both (add " (2)")': "keep-both",
    "Overwrite": "overwrite",
}

GREEN = "#16a34a"
BLUE = "#2563eb"
TEAL = "#0d9488"
YELLOW = "#ca8a04"
GREY = "#64748b"
RED = "#dc2626"
ACCENT = "#1e40af"

# log line mark -> colour, and the counters shown as tiles
MARK_COLOURS = {"+": GREEN, ">": BLUE, "=": YELLOW, "!": RED, "·": GREY}
TILES = [
    ("converted", "Converted", GREEN),
    ("moved", "Moved", BLUE),
    ("remuxed", "Remuxed", TEAL),
    ("skipped", "Skipped", YELLOW),
    ("ignored", "Ignored", GREY),
    ("error", "Errors", RED),
]
POLL_MS = 100
EVENTS_PER_POLL = 500


def open_path(path: Path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class FilterPage(QWidget):
    title = "Music Filter"
    status_message = pyqtSignal(str)
    task_stopped = pyqtSignal()

    def __init__(self, ui_config: UiConfig, parent=None):
        super().__init__(parent)
        self.ui_config = ui_config
        self.settings = QSettings("SmallToolbox", "MusicResamplerQt")
        self.events: queue.Queue = queue.Queue()
        self.worker: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.started = 0.0
        self.dry_run_active = False
        self._closing = False
        self.autotag_ok = False
        self.ffmpeg_error = ""

        engine.set_handle_dir(self._setting("handle_dir", str(engine.HANDLE_DIR)))

        # ---- folders ----
        self.input_edit = QLineEdit(self._setting("input", ""))
        self.output_edit = QLineEdit(self._setting("output", ""))
        self.handle_edit = QLineEdit(str(engine.HANDLE_DIR))
        self.input_edit.setPlaceholderText("Every audio file in here is processed (sub-folders too)")
        self.output_edit.setPlaceholderText("Your 48 kHz Opus library")
        self.handle_edit.setToolTip(
            "Folder containing music-autotag/ (online lyrics and covers) and "
            "ncm2music.py (NetEase .ncm). Optional."
        )
        self.handle_edit.editingFinished.connect(self._handle_dir_changed)

        folders = QGroupBox("Folders")
        grid = QGridLayout(folders)
        rows = (
            ("Input", self.input_edit),
            ("Output", self.output_edit),
            ("Helpers (MusicHandleCode)", self.handle_edit),
        )
        for row, (label, edit) in enumerate(rows):
            browse = QPushButton("Browse...")
            browse.setObjectName("secondary")
            browse.clicked.connect(lambda _=False, e=edit: self._browse(e))
            grid.addWidget(QLabel(label), row, 0)
            grid.addWidget(edit, row, 1)
            grid.addWidget(browse, row, 2)
        grid.setColumnStretch(1, 1)

        # ---- options ----
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(1, 32)
        self.workers_spin.setValue(int(self._setting(
            "workers", max(1, min(8, (os.cpu_count() or 4) // 2)))))
        self.workers_spin.setMinimumWidth(self.fontMetrics().horizontalAdvance("888") + 56)
        self.on_exists_combo = QComboBox()
        self.on_exists_combo.addItems(list(ON_EXISTS))
        self.on_exists_combo.setCurrentText(self._setting("on_exists", next(iter(ON_EXISTS))))
        self.on_exists_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        fixed = QLabel(f"Opus · {engine.DONE_RATE} Hz · {engine.OPUS_BITRATE.rstrip('k')} kbps")
        fixed.setObjectName("fixedFormat")

        self.online_check = QCheckBox("Find missing lyrics && covers online")
        self.online_check.setChecked(self._setting("online", True) in (True, "true"))
        self.verify_check = QCheckBox("Also re-check existing lyrics/tags (slower)")
        self.verify_check.setChecked(self._setting("verify", False) in (True, "true"))
        self.dry_run_check = QCheckBox("Preview only: change nothing, write the plan to the log")
        self.online_check.toggled.connect(self._sync_checks)
        self.dry_run_check.toggled.connect(self._update_start_label)

        self.tool_labels = {name: QLabel() for name in ("ffmpeg", "music-autotag", "ncm2music")}
        for label in self.tool_labels.values():
            label.setObjectName("pill")
        self.helper_warning = ElidedLabel("")
        self.helper_warning.setObjectName("warning")

        options = QGroupBox("Options")
        opt = QVBoxLayout(options)
        line1 = QHBoxLayout()
        line1.addWidget(QLabel("Parallel jobs:"))
        line1.addWidget(self.workers_spin)
        line1.addSpacing(20)
        line1.addWidget(QLabel("If output file exists:"))
        line1.addWidget(self.on_exists_combo)
        line1.addSpacing(20)
        line1.addWidget(QLabel("Output format:"))
        line1.addWidget(fixed)
        line1.addStretch(1)
        line2 = QHBoxLayout()
        line2.addWidget(self.online_check)
        line2.addSpacing(20)
        line2.addWidget(self.verify_check)
        line2.addStretch(1)
        line3 = QHBoxLayout()
        line3.addWidget(self.dry_run_check)
        line3.addStretch(1)
        line3.addWidget(QLabel("Tools:"))
        for label in self.tool_labels.values():
            line3.addWidget(label)
        opt.addLayout(line1)
        opt.addLayout(line2)
        opt.addLayout(line3)
        opt.addWidget(self.helper_warning)

        # ---- actions ----
        self.start_button = QPushButton("Start")
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("danger")
        self.stop_button.setEnabled(False)
        self.start_button.clicked.connect(self.start)
        self.stop_button.clicked.connect(self.request_stop)
        open_output = QPushButton("Open output")
        open_logs = QPushButton("Open log folder")
        for button in (open_output, open_logs):
            button.setObjectName("secondary")
        open_output.clicked.connect(self._open_output)
        open_logs.clicked.connect(self._open_logs)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setFormat("%v / %m")
        self.status_label = ElidedLabel("Choose an input and an output folder, then press Start.")
        self.status_label.setObjectName("statusLine")

        actions = QHBoxLayout()
        actions.addWidget(self.start_button)
        actions.addWidget(self.stop_button)
        actions.addSpacing(12)
        actions.addWidget(self.status_label, 1)
        actions.addWidget(open_output)
        actions.addWidget(open_logs)

        # ---- counters ----
        tiles = QHBoxLayout()
        self.tile_values: dict[str, QLabel] = {}
        value_font = QFont(self.font())
        value_font.setPointSize(int(self.ui_config.font_size * 1.4))
        value_font.setBold(True)
        for key, label, colour in TILES:
            tile = QFrame()
            tile.setObjectName("tile")
            tile.setStyleSheet(f"QFrame#tile {{ border-top: 4px solid {colour}; }}")
            box = QHBoxLayout(tile)
            box.setContentsMargins(12, 4, 12, 4)
            box.setSpacing(10)
            value = QLabel("0")
            value.setFont(value_font)
            value.setStyleSheet(f"color: {colour}; background: transparent;")
            name = QLabel(label)
            name.setObjectName("tileLabel")
            box.addWidget(value)
            box.addWidget(name)
            box.addStretch(1)
            tiles.addWidget(tile, 1)
            self.tile_values[key] = value

        # ---- log ----
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(LOG_MAX_LINES)
        self.log.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.log.setFont(monospace_font(self.ui_config.log_font_size))

        layout = QVBoxLayout(self)
        layout.addWidget(folders)
        layout.addWidget(options)
        layout.addLayout(actions)
        layout.addWidget(self.progress)
        layout.addLayout(tiles)
        layout.addWidget(self.log, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll)
        self._refresh_tools()
        self._update_start_label()
        if self.ffmpeg_error:
            self._append("! " + self.ffmpeg_error)
            self.status_label.setFullText("ffmpeg missing: see the log below.")
        else:
            self._append("Ready. Pick the folders and press Start.", GREY)

    # ---- settings ---------------------------------------------------------
    def _setting(self, key: str, default):
        return self.settings.value(f"filter/{key}", default)

    def _save(self) -> None:
        values = {
            "input": self.input_edit.text().strip(),
            "output": self.output_edit.text().strip(),
            "handle_dir": self.handle_edit.text().strip(),
            "workers": self.workers_spin.value(),
            "on_exists": self.on_exists_combo.currentText(),
            "online": self.online_check.isChecked(),
            "verify": self.verify_check.isChecked(),
        }
        for key, value in values.items():
            self.settings.setValue(f"filter/{key}", value)
        self.settings.sync()

    # ---- helpers / tool status ---------------------------------------------
    def _handle_dir_changed(self) -> None:
        text = self.handle_edit.text().strip()
        if text and Path(text).expanduser() != engine.HANDLE_DIR:
            engine.set_handle_dir(text)
            self._refresh_tools()

    def _refresh_tools(self) -> None:
        _, _, self.ffmpeg_error = engine.check_tools()
        autotag_error = engine.autotag_error()
        ncm_ok = bool(engine.load_ncm())
        states = {
            "ffmpeg": (not self.ffmpeg_error, self.ffmpeg_error),
            "music-autotag": (not autotag_error, autotag_error),
            "ncm2music": (ncm_ok, "" if ncm_ok else f"ncm2music.py not found in {engine.HANDLE_DIR}"),
        }
        for name, (ok, error) in states.items():
            label = self.tool_labels[name]
            label.setText(("● " if ok else "✕ ") + name)
            label.setStyleSheet(f"color: {GREEN if ok else RED};")
            label.setToolTip(error or "available")
        self.autotag_ok = not autotag_error
        if autotag_error:
            self.online_check.setChecked(False)
            self.helper_warning.setFullText(
                "music-autotag not found: set the Helpers folder to enable online lyrics/covers.")
            self.helper_warning.setToolTip(autotag_error)
        self.helper_warning.setVisible(bool(autotag_error))
        self._sync_checks()

    # ---- small UI helpers --------------------------------------------------
    def _sync_checks(self) -> None:
        busy = self.is_busy()
        self.online_check.setEnabled(self.autotag_ok and not busy)
        self.verify_check.setEnabled(self.online_check.isChecked() and not busy)

    def _update_start_label(self) -> None:
        self.start_button.setText("Preview" if self.dry_run_check.isChecked() else "Start")

    def _set_tiles(self, counts: dict) -> None:
        for key, label in self.tile_values.items():
            label.setText(str(counts.get(key, 0)))

    def _set_running(self, running: bool) -> None:
        for widget in (self.input_edit, self.output_edit, self.handle_edit, self.workers_spin,
                       self.on_exists_combo, self.dry_run_check, self.start_button):
            widget.setEnabled(not running)
        self.stop_button.setEnabled(running)
        self._sync_checks()

    def _browse(self, edit: QLineEdit) -> None:
        start = edit.text().strip() or str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "Choose folder", start)
        if folder:
            edit.setText(folder)
            if edit is self.handle_edit:
                self._handle_dir_changed()

    def _open_output(self) -> None:
        path = Path(self.output_edit.text().strip())
        if path.is_dir():
            open_path(path)

    def _open_logs(self) -> None:
        path = Path(self.output_edit.text().strip()) / engine.LOG_DIR_NAME
        if path.is_dir():
            open_path(path)
        else:
            QMessageBox.information(self, self.title, "No logs yet: they are created by the first run.")

    # ---- run ----------------------------------------------------------------
    def is_busy(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    def start(self) -> None:
        inp, out = self.input_edit.text().strip(), self.output_edit.text().strip()
        if not inp or not Path(inp).is_dir():
            QMessageBox.critical(self, self.title, "Please choose an existing input folder.")
            return
        if not out:
            QMessageBox.critical(self, self.title, "Please choose an output folder.")
            return
        if Path(inp).resolve() == Path(out).resolve():
            QMessageBox.critical(self, self.title, "Input and output must be different folders.")
            return
        self._refresh_tools()
        if self.ffmpeg_error:
            QMessageBox.critical(self, self.title, self.ffmpeg_error)
            return
        dry_run = self.dry_run_check.isChecked()
        if not dry_run:
            answer = QMessageBox.question(
                self,
                self.title,
                "Files in the input folder will be MOVED or CONVERTED into the output folder.\n"
                "Originals are deleted after a successful conversion.\n\n"
                "Every change is recorded in the output folder's _MusicFilter_logs.\n\nContinue?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
        self._save()
        settings = engine.Settings(
            input_dir=Path(inp),
            output_dir=Path(out),
            workers=self.workers_spin.value(),
            on_exists=ON_EXISTS[self.on_exists_combo.currentText()],
            online_tags=self.online_check.isChecked(),
            verify=self.verify_check.isChecked(),
            dry_run=dry_run,
        )
        self.stop_event.clear()
        self.events = queue.Queue()
        self.log.clear()
        self.progress.setRange(0, 0)
        self._set_tiles({})
        self.started = 0.0
        self.dry_run_active = dry_run
        self.status_label.setFullText("Starting...")
        events, stop_event = self.events, self.stop_event

        def emit(kind, **kw):
            events.put((kind, kw))

        def work():
            try:
                counts = engine.Converter(settings, emit, stop_event).run()
                emit("done", counts=dict(counts))
            except Exception as exc:
                emit("log", text=f"! {type(exc).__name__}: {exc}")
                emit("done", error=str(exc))

        self.worker = threading.Thread(target=work, name="music-filter", daemon=True)
        self.worker.start()
        self._set_running(True)
        self.timer.start(POLL_MS)

    def request_stop(self) -> None:
        if not self.is_busy():
            return
        self.stop_event.set()
        self.stop_button.setEnabled(False)
        self.status_label.setFullText("Stopping: running conversions are cancelled, sources are kept...")

    def stop_for_close(self) -> None:
        self._closing = True
        self.request_stop()

    # ---- event loop -------------------------------------------------------
    def _append(self, text: str, colour: str = "") -> None:
        cursor = self.log.textCursor()
        cursor.movePosition(QTextCursor.End)
        for line in text.split("\n"):
            self._insert_line(cursor, line, colour)
        self.log.setTextCursor(cursor)
        self.log.ensureCursorVisible()

    @staticmethod
    def _format(colour: str = "", bold: bool = False) -> QTextCharFormat:
        fmt = QTextCharFormat()
        if colour:
            fmt.setForeground(QColor(colour))
        if bold:
            fmt.setFontWeight(QFont.Bold)
        return fmt

    def _insert_line(self, cursor: QTextCursor, line: str, colour: str) -> None:
        if not self.log.document().isEmpty():
            cursor.insertBlock()
        mark = line[:1]
        if not colour and mark in MARK_COLOURS and line[1:2] == " ":
            # "+ converted      Pop/Song.mp3  ->  Pop/Song.opus  [notes]"
            head, rest = line[:17], line[17:]
            body, sep, notes = rest.partition("  [")
            cursor.insertText(head, self._format(MARK_COLOURS[mark], bold=True))
            cursor.insertText(body, self._format())
            if sep:
                cursor.insertText(sep + notes, self._format(GREY))
            return
        bold = False
        if not colour:
            if line.startswith(("log:", "Input:", "Output:", "Opus ", "found ")):
                colour = GREY
            elif " in " in line and line.rstrip().endswith(("s", "[stopped]")) and (
                    "PREVIEW" in line or any(w in line for w, _, _ in TILES) or "no files" in line):
                colour, bold = ACCENT, True
        cursor.insertText(line, self._format(colour, bold))

    def _poll(self) -> None:
        try:
            for _ in range(EVENTS_PER_POLL):
                kind, kw = self.events.get_nowait()
                if kind == "log":
                    self._append(kw["text"])
                elif kind == "progress":
                    self._on_progress(kw)
                elif kind == "done":
                    self._on_done(kw)
        except queue.Empty:
            pass
        if not self.is_busy() and self.events.empty():
            self.timer.stop()
            self._set_running(False)
            self.task_stopped.emit()

    def _on_progress(self, kw: dict) -> None:
        done, total = kw["done"], max(1, kw["total"])
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        text = f"{kw['phase']} · {done} / {kw['total']} · {done * 100 // total}%"
        if kw["phase"] == "Processing":
            if not self.started:
                self.started = time.monotonic()
            self._set_tiles(kw.get("counts") or {})
            elapsed = time.monotonic() - self.started
            if done and done < total:
                left = elapsed / done * (total - done)
                text += f" · about {int(left // 60)}m {int(left % 60):02d}s left"
        self.status_label.setFullText(text)

    def _on_done(self, kw: dict) -> None:
        if self.progress.maximum() == 0:
            self.progress.setRange(0, 1)
        if kw.get("error"):
            self.status_label.setFullText(f"Failed: {kw['error']}")
            self.status_message.emit(f"Music Filter failed: {kw['error']}")
            if not self._closing:
                QMessageBox.critical(self, self.title, kw["error"])
            return
        counts = kw.get("counts") or {}
        self._set_tiles(counts)
        took = time.monotonic() - self.started if self.started else 0
        what = ("Stopped" if self.stop_event.is_set() else
                "Preview finished" if self.dry_run_active else "Finished")
        text = f"{what} · {sum(counts.values())} files · {took:.0f}s"
        self.status_label.setFullText(text)
        self.status_message.emit(f"Music Filter: {text}")
