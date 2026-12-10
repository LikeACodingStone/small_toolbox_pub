from __future__ import annotations

import os
from pathlib import Path

from PyQt5.QtCore import QAbstractTableModel, QModelIndex, Qt

from .models import AudioFile


# Status sits next to File so it stays visible without horizontal scrolling.
(
    COL_FILE,
    COL_STATUS,
    COL_FORMAT,
    COL_RATE,
    COL_KBPS,
    COL_TARGET_RATE,
    COL_TARGET_KBPS,
    COL_OUTPUT,
    COL_MESSAGE,
) = range(9)
NUMERIC_COLUMNS = {COL_RATE, COL_KBPS, COL_TARGET_RATE, COL_TARGET_KBPS}

HEADERS = [
    "File",
    "Status",
    "Format",
    "Original Hz",
    "Original kbps",
    "Target Hz",
    "Target kbps",
    "Output",
    "Message",
]


class AudioTableModel(QAbstractTableModel):
    """Table model over the scanned files.

    Qt only asks for the rows currently on screen, so showing or updating tens
    of thousands of files costs the same as showing a few dozen. (A
    QTableWidget creates one item object per cell up front, which stalls the
    UI on large music folders.)
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._files: list[AudioFile] = []
        self._folder_prefix = ""

    def set_files(self, files: list[AudioFile], folder: Path | None) -> None:
        self.beginResetModel()
        self._files = files
        self._folder_prefix = os.path.join(str(folder), "") if folder is not None else ""
        self.endResetModel()

    def rows_changed(self, rows) -> None:
        rows = sorted(set(rows))
        if not rows:
            return
        last_col = self.columnCount() - 1
        # Emit one signal per contiguous block of rows.
        start = previous = rows[0]
        for row in rows[1:] + [None]:
            if row is not None and row == previous + 1:
                previous = row
                continue
            self.dataChanged.emit(self.index(start, 0), self.index(previous, last_col))
            if row is not None:
                start = previous = row

    def all_rows_changed(self) -> None:
        if self._files:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._files) - 1, self.columnCount() - 1),
            )

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._files)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            if orientation == Qt.Horizontal:
                return HEADERS[section]
            return str(section + 1)
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self._files):
            return None
        audio = self._files[index.row()]
        col = index.column()
        if role == Qt.DisplayRole:
            return self.display_text(audio, col)
        if role == Qt.ToolTipRole:
            if col == COL_FILE:
                return str(audio.source_path)
            if col == COL_OUTPUT:
                return str(audio.output_path)
            if col == COL_MESSAGE and audio.message:
                return audio.message
            return None
        if role == Qt.TextAlignmentRole and col in NUMERIC_COLUMNS:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    def display_path(self, path: Path) -> str:
        text = str(path)
        if self._folder_prefix and text.startswith(self._folder_prefix):
            return text[len(self._folder_prefix):]
        return text

    def display_text(self, audio: AudioFile, col: int) -> str:
        if col == COL_FILE:
            return audio.source_path.name
        if col == COL_STATUS:
            return audio.status
        if col == COL_FORMAT:
            return audio.format_name
        if col == COL_RATE:
            return str(audio.sample_rate or "")
        if col == COL_KBPS:
            return f"{audio.bitrate_kbps:.0f}" if audio.bitrate_kbps is not None else ""
        if col == COL_TARGET_RATE:
            return str(audio.target_sample_rate or "")
        if col == COL_TARGET_KBPS:
            return audio.target_bitrate
        if col == COL_OUTPUT:
            return self.display_path(audio.output_path)
        if col == COL_MESSAGE:
            return audio.message.splitlines()[0] if audio.message else ""
        return ""
