"""Opus Resampler page: scan a folder, convert/resample to Opus, delete sources."""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import QEvent, QThread, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QProgressBar,
    QSpinBox,
    QSplitter,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .config import UiConfig
from .models import (
    AudioFile,
    OPUS_AUDIO_EXTENSIONS,
    SOURCE_DELETE_EXTENSIONS,
    TARGET_SAMPLE_RATES,
    target_bitrate_auto,
    target_sample_rate_with_limit,
)
from .platform_utils import system_name, worker_count
from .table_model import COL_FILE, COL_MESSAGE, COL_OUTPUT, HEADERS, AudioTableModel
from .widgets import LOG_MAX_LINES, ElidedLabel, monospace_font
from .workers import ConvertWorker, DeleteWorker, ScanWorker


class ResamplerPage(QWidget):
    """Scan a folder, convert/resample audio to Opus, delete converted sources."""

    title = "Opus Resampler"
    # Text for the window's status bar.
    status_message = pyqtSignal(str)
    # Emitted when a background task has fully stopped.
    task_stopped = pyqtSignal()

    def __init__(self, ui_config: UiConfig, parent=None):
        super().__init__(parent)
        self.ui_config = ui_config
        self.folder: Path | None = None
        self.files: list[AudioFile] = []
        self.file_index: dict[Path, int] = {}
        # Not named "thread": that would shadow QObject.thread().
        self.task_thread: QThread | None = None
        self.worker = None
        self._closing = False  # the window is closing: no error pop-ups

        self.table_model = AudioTableModel(self)
        self.table = QTableView()
        self.table.setModel(self.table_model)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideMiddle)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        header = self.table.horizontalHeader()
        # Interactive (user-resizable) columns with widths computed once per
        # scan. ResizeToContents re-measures every row on each change and makes
        # large tables freeze.
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setDefaultAlignment(Qt.AlignCenter)
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(40)
        self._column_widths: list[int] = []
        self._user_resized_columns = False
        self._resizing_columns = False
        header.sectionResized.connect(self._on_section_resized)
        self.table.viewport().installEventFilter(self)
        row_height = max(self.ui_config.table_row_height, self.fontMetrics().height() + 14)
        self.table.verticalHeader().setDefaultSectionSize(row_height)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(LOG_MAX_LINES)
        self.log.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.log.setFont(monospace_font(self.ui_config.log_font_size))

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setFormat("%v / %m")

        self.sample_rate_combo = QComboBox()
        self.sample_rate_combo.addItem("Auto mapping", None)
        for value in TARGET_SAMPLE_RATES:
            self.sample_rate_combo.addItem(f"{value} Hz", value)
        self.sample_rate_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.sample_rate_combo.currentIndexChanged.connect(self.apply_target_settings)

        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(1, 64)
        self.workers_spin.setValue(worker_count())
        self.workers_spin.setMinimumWidth(self.fontMetrics().horizontalAdvance("888") + 56)

        self.overwrite_check = QCheckBox("Overwrite existing opus")

        self.open_button = QPushButton("Open Folder")
        self.scan_button = QPushButton("Rescan")
        self.convert_button = QPushButton("Convert to Opus")
        self.delete_button = QPushButton("Delete FLAC/MP3 with Opus")
        self.cancel_button = QPushButton("Cancel")
        self.delete_button.setToolTip(
            "Deletes FLAC/MP3 sources only when the matching .opus output exists."
        )
        self.cancel_button.setToolTip("Stop the running scan, conversion or delete task.")

        self.open_button.clicked.connect(self.choose_folder)
        self.scan_button.clicked.connect(self.scan_folder)
        self.convert_button.clicked.connect(self.convert_files)
        self.delete_button.clicked.connect(self.delete_sources)
        self.cancel_button.clicked.connect(self.cancel_task)

        self.folder_label = ElidedLabel("No folder selected")
        self.folder_label.setObjectName("folderLabel")

        # Two rows so nothing has to be squeezed: actions on top, settings below.
        actions = QHBoxLayout()
        actions.addWidget(self.open_button)
        actions.addWidget(self.scan_button)
        actions.addWidget(self.folder_label, 1)
        actions.addWidget(self.convert_button)
        actions.addWidget(self.delete_button)
        actions.addWidget(self.cancel_button)

        settings = QHBoxLayout()
        settings.addWidget(QLabel("Max sample rate:"))
        settings.addWidget(self.sample_rate_combo)
        settings.addSpacing(16)
        settings.addWidget(QLabel("Workers:"))
        settings.addWidget(self.workers_spin)
        settings.addSpacing(16)
        settings.addWidget(self.overwrite_check)
        settings.addStretch(1)

        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.addWidget(self.table)
        self.splitter.addWidget(self.log)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setChildrenCollapsible(False)

        layout = QVBoxLayout(self)
        layout.addLayout(actions)
        layout.addLayout(settings)
        layout.addWidget(self.splitter, 1)
        layout.addWidget(self.progress)

        self.set_busy(False)
        self.append_log(f"System: {system_name()}, default workers: {worker_count()}")

    def set_initial_log_height(self, window_height: int) -> None:
        # Log gets its configured height but never more than a quarter of the
        # window, so the table always keeps most of the space. Drag the
        # splitter handle to change it.
        log_height = min(self.ui_config.log_max_height, window_height // 4)
        self.splitter.setSizes([max(1, window_height - log_height), log_height])

    def append_log(self, text: str) -> None:
        self.log.appendPlainText(text)
        first_line = text.splitlines()[0] if text else ""
        self.status_message.emit(first_line)

    def is_busy(self) -> bool:
        return self.is_task_running()

    def stop_for_close(self) -> None:
        """Cancel the running task because the window is closing."""
        self._closing = True
        self.cancel_task()

    def is_task_running(self) -> bool:
        try:
            return self.task_thread is not None and self.task_thread.isRunning()
        except RuntimeError:
            self.task_thread = None
            return False

    def set_busy(self, busy: bool) -> None:
        for widget in (
            self.open_button,
            self.scan_button,
            self.convert_button,
            self.delete_button,
            self.sample_rate_combo,
            self.workers_spin,
            self.overwrite_check,
        ):
            widget.setEnabled(not busy)
        if not busy and self.folder is None:
            self.scan_button.setEnabled(False)
        self.cancel_button.setEnabled(busy)
        self.cancel_button.setText("Cancel")

    def choose_folder(self) -> None:
        start_dir = str(self.folder) if self.folder else ""
        folder = QFileDialog.getExistingDirectory(self, "Choose music folder", start_dir)
        if not folder:
            return
        self.folder = Path(folder)
        self.folder_label.setFullText(str(self.folder))
        self.append_log(f"Selected folder: {self.folder}")
        self.scan_folder()

    def selected_target_rate(self) -> int | None:
        return self.sample_rate_combo.currentData()

    def is_opus_resample_mode(self) -> bool:
        return bool(self.files) and all(
            audio.source_path.suffix.lower() in OPUS_AUDIO_EXTENSIONS
            for audio in self.files
        )

    def needs_downsample(self, audio: AudioFile) -> bool:
        return (
            audio.sample_rate is not None
            and audio.target_sample_rate is not None
            and audio.sample_rate > audio.target_sample_rate
        )

    def update_conversion_mode(self) -> None:
        self.convert_button.setText(
            "Resample Opus" if self.is_opus_resample_mode() else "Convert to Opus"
        )

    def apply_target_settings(self) -> None:
        target = self.selected_target_rate()
        for audio in self.files:
            audio.target_sample_rate = target_sample_rate_with_limit(audio.sample_rate, target)
            audio.target_bitrate = target_bitrate_auto(
                audio.bitrate_kbps,
                audio.source_path.suffix,
                target_sample_rate_hz=audio.target_sample_rate,
                source_sample_rate_hz=audio.sample_rate,
            )
        self.table_model.all_rows_changed()
        self.update_conversion_mode()

    def scan_folder(self) -> None:
        if not self.folder:
            QMessageBox.information(self, "No folder", "Please open a folder first.")
            return
        self.start_worker(
            ScanWorker(self.folder, self.selected_target_rate(), self.workers_spin.value()),
            self.on_scan_finished,
            "Scanning audio files...",
        )

    def convert_files(self) -> None:
        files = [audio for audio in self.files if audio.status != "Probe failed"]
        if not files:
            QMessageBox.information(self, "No files", "No scannable audio files are loaded.")
            return

        start_message = "Converting audio files..."
        if self.is_opus_resample_mode():
            files = [audio for audio in files if self.needs_downsample(audio)]
            if not files:
                QMessageBox.information(
                    self,
                    "No downsample needed",
                    "Choose a max sample rate lower than at least one loaded Opus file.",
                )
                return
            start_message = "Resampling Opus files..."

        self.start_worker(
            ConvertWorker(files, self.workers_spin.value(), self.overwrite_check.isChecked()),
            self.on_convert_finished,
            start_message,
        )

    def delete_sources(self) -> None:
        candidates = [
            audio for audio in self.files
            if audio.source_path.suffix.lower() in SOURCE_DELETE_EXTENSIONS
        ]
        if not candidates:
            QMessageBox.information(self, "No sources", "No FLAC/MP3 files are loaded.")
            return
        answer = QMessageBox.question(
            self,
            "Confirm deletion",
            (
                f"{len(candidates)} FLAC/MP3 files will be checked in the background.\n"
                "Only files with an existing matching opus output will be deleted. Continue?"
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self.start_worker(
            DeleteWorker(candidates, self.workers_spin.value()),
            self.on_delete_finished,
            "Checking and deleting source files...",
        )

    def start_worker(self, worker, finished_slot, start_message: str) -> None:
        if self.is_task_running():
            QMessageBox.information(self, "Busy", "A background task is still running.")
            return

        self.set_busy(True)
        self.progress.setRange(0, 0)
        self.append_log(start_message)

        thread = QThread(self)
        self.task_thread = thread
        self.worker = worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self.on_progress)
        worker.log.connect(self.append_log)
        worker.finished.connect(finished_slot)
        worker.finished.connect(thread.quit)
        worker.cancelled.connect(self.on_worker_cancelled)
        worker.cancelled.connect(thread.quit)
        worker.failed.connect(self.on_worker_failed)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self.on_worker_thread_finished)
        thread.finished.connect(thread.deleteLater)
        thread.start()

    def cancel_task(self) -> None:
        if self.worker is None or not self.is_task_running():
            return
        self.worker.cancel()
        self.cancel_button.setEnabled(False)
        self.cancel_button.setText("Cancelling...")
        self.append_log("Cancelling: stopping running ffmpeg/ffprobe processes...")

    def on_worker_thread_finished(self) -> None:
        self.worker = None
        self.task_thread = None
        self.set_busy(False)
        self.task_stopped.emit()

    def on_progress(self, done: int, total: int, payload) -> None:
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(done)
        if isinstance(payload, list):
            rows = []
            for audio in payload:
                row = self.update_audio(audio)
                if row is not None:
                    rows.append(row)
                if audio.status in {"Failed", "Delete failed"} or "output larger" in audio.message.lower():
                    first_line = audio.message.splitlines()[0] if audio.message else ""
                    self.append_log(f"{audio.source_path.name}: {audio.status} - {first_line}")
            self.refresh_rows(rows)
            self.status_message.emit(f"Processed {done}/{total}")
        else:
            self.status_message.emit(f"Scanning {done}/{total}: {payload}")

    def on_scan_finished(self, files: list[AudioFile]) -> None:
        self.files = files
        self.populate_table()
        self.update_conversion_mode()
        self.progress.setRange(0, max(1, len(files)))
        self.progress.setValue(len(files))
        self.append_log(f"Scan complete: {len(files)} audio files.")
        if self.is_opus_resample_mode():
            self.append_log("Opus resample mode: choose a lower max sample rate, then click Resample Opus.")

    def apply_results(self, results: list[AudioFile]) -> None:
        rows = [row for row in (self.update_audio(audio) for audio in results) if row is not None]
        self.refresh_rows(rows)

    def on_convert_finished(self, results: list[AudioFile]) -> None:
        self.apply_results(results)
        self.append_log("Opus resampling finished." if self.is_opus_resample_mode() else "Conversion finished.")

    def on_delete_finished(self, results: list[AudioFile]) -> None:
        self.apply_results(results)
        deleted_count = sum(1 for audio in results if audio.status == "Deleted source")
        if deleted_count:
            self.files = [audio for audio in self.files if audio.status != "Deleted source"]
            self.populate_table()
            self.append_log(f"Removed deleted source rows from table: {deleted_count}")
        self.append_log("Delete check finished.")

    def on_worker_cancelled(self, results: list[AudioFile]) -> None:
        if isinstance(self.worker, DeleteWorker):
            self.on_delete_finished(results)
        else:
            self.apply_results(results)
        self.append_log("Task cancelled." + (f" {len(results)} files were processed before stopping." if results else ""))

    def on_worker_failed(self, message: str) -> None:
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.append_log(f"Error: {message}")
        if not self._closing:
            QMessageBox.critical(self, "Error", message)

    def update_audio(self, updated: AudioFile) -> int | None:
        """Store an updated result; return its table row, or None if it is not shown."""
        index = self.file_index.get(updated.source_path)
        if index is not None and 0 <= index < len(self.files):
            self.files[index] = updated
            return index
        return None

    def refresh_rows(self, rows) -> None:
        self.table_model.rows_changed(rows)

    def populate_table(self) -> None:
        self.file_index = {audio.source_path: row for row, audio in enumerate(self.files)}
        self.table_model.set_files(self.files, self.folder)
        self.fit_columns()

    def _measure_columns(self) -> list[int]:
        """Width each column needs for its header and typical values.

        Measures at most a few hundred rows with font metrics, which stays fast
        on folders with tens of thousands of files. Cached per scan.
        """
        header_metrics = self.table.horizontalHeader().fontMetrics()
        cell_metrics = self.table.fontMetrics()
        model = self.table_model
        sample = self.files[:300]
        widths = []
        for col, title in enumerate(HEADERS):
            width = header_metrics.horizontalAdvance(title) + 24
            for audio in sample:
                text = model.display_text(audio, col)
                width = max(width, cell_metrics.horizontalAdvance(text) + 16)
            widths.append(width)
        return widths

    def fit_columns(self, remeasure: bool = True) -> None:
        """Fit every column into the visible table width (no sideways scrolling).

        Short columns (status, rates, bitrates) get their full width. The
        remaining space is shared by File, Output and Message, which are
        shortened with "..." when needed; hover a cell for the full text.
        Stops once the user drags a column edge, until the next scan.
        """
        if remeasure or not self._column_widths:
            self._column_widths = self._measure_columns()
            self._user_resized_columns = False
        if self._user_resized_columns:
            return
        needed = self._column_widths
        available = self.table.viewport().width()
        if available <= 0:
            return

        flexible = {COL_FILE: 0.45, COL_OUTPUT: 0.22, COL_MESSAGE: 0.33}
        widths = list(needed)
        fixed_total = sum(w for col, w in enumerate(needed) if col not in flexible)
        room = available - fixed_total
        flex_needed = sum(needed[col] for col in flexible)
        if flex_needed > room:
            minimum = self.table.horizontalHeader().minimumSectionSize()
            # Share the room by weight, but never give a column more than it
            # needs; whatever a short column leaves over goes to the others.
            remaining = dict(flexible)
            left = max(room, minimum * len(flexible))
            while remaining:
                weight_sum = sum(remaining.values())
                capped = {
                    col for col in remaining
                    if needed[col] <= left * remaining[col] / weight_sum
                }
                if not capped:
                    for col, weight in remaining.items():
                        widths[col] = max(minimum, int(left * weight / weight_sum))
                    break
                for col in capped:
                    widths[col] = needed[col]
                    left -= needed[col]
                    del remaining[col]

        # Message (last column) takes any leftover space so the row is filled.
        leftover = available - sum(widths)
        if leftover > 0:
            widths[COL_MESSAGE] += leftover

        header = self.table.horizontalHeader()
        self._resizing_columns = True
        try:
            for col, width in enumerate(widths):
                header.resizeSection(col, width)
        finally:
            self._resizing_columns = False

    def _on_section_resized(self, *_args) -> None:
        if not self._resizing_columns:
            self._user_resized_columns = True

    def eventFilter(self, watched, event) -> bool:
        if watched is self.table.viewport() and event.type() == QEvent.Resize:
            self.fit_columns(remeasure=False)
        return super().eventFilter(watched, event)
