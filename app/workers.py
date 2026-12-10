from __future__ import annotations

import os
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from pathlib import Path

from PyQt5.QtCore import QObject, pyqtSignal, pyqtSlot

from .ffmpeg_tools import TaskCancelled, convert_audio, require_tools
from .models import AudioFile, SOURCE_DELETE_EXTENSIONS
from .platform_utils import delete_file
from .scanner import scan_audio_files


# ffmpeg runs at lowered priority, so it can use all but one core without
# starving the UI.
MAX_FFMPEG_WORKERS = max(1, (os.cpu_count() or 2) - 1)

# At most this many progress signals per second reach the UI thread. Emitting
# one signal per file floods the Qt event loop on big folders and freezes the
# window.
PROGRESS_INTERVAL_SECONDS = 0.25


class BaseWorker(QObject):
    # progress(done, total, payload): payload is a str (scan) or a list of
    # AudioFile results finished since the previous progress signal.
    progress = pyqtSignal(int, int, object)
    log = pyqtSignal(str)
    finished = pyqtSignal(list)
    cancelled = pyqtSignal(list)
    failed = pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__()
        self._cancel_event = threading.Event()
        self._last_progress = 0.0

    def cancel(self) -> None:
        """Thread-safe: called from the UI thread while run() is busy."""
        self._cancel_event.set()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def _progress_due(self, done: int, total: int) -> bool:
        now = time.monotonic()
        if done >= total or now - self._last_progress >= PROGRESS_INTERVAL_SECONDS:
            self._last_progress = now
            return True
        return False


class ScanWorker(BaseWorker):
    def __init__(self, folder: Path, target_sample_rate: int | None, workers: int):
        super().__init__()
        self.folder = folder
        self.target_sample_rate = target_sample_rate
        self.workers = workers

    @pyqtSlot()
    def run(self) -> None:
        try:
            ffprobe, _ffmpeg = require_tools()
            self.log.emit(f"ffprobe: {ffprobe}")
            self.log.emit(f"Scan workers: {max(1, self.workers)}, folder: {self.folder}")

            def on_progress(done: int, total: int, name: str) -> None:
                if self._progress_due(done, total):
                    self.progress.emit(done, total, name)

            files = scan_audio_files(
                self.folder,
                self.target_sample_rate,
                self.workers,
                progress=on_progress,
                ffprobe_path=ffprobe,
                cancel_event=self._cancel_event,
            )
            failed = [audio for audio in files if audio.status == "Probe failed"]
            for audio in failed[:50]:
                first_line = audio.message.splitlines()[0] if audio.message else ""
                self.log.emit(f"Probe failed: {audio.source_path.name} - {first_line}")
            if len(failed) > 50:
                self.log.emit(f"... and {len(failed) - 50} more probe failures")
            self.finished.emit(files)
        except TaskCancelled:
            self.cancelled.emit([])
        except Exception as exc:
            self.failed.emit(str(exc))


class _BatchWorker(BaseWorker):
    """Runs one job per file in a thread pool and reports results in batches."""

    def __init__(self, files: list[AudioFile], workers: int):
        super().__init__()
        # Work on copies so the UI thread's objects are never mutated here.
        self.files = [replace(audio) for audio in files]
        self.workers = workers

    def _process(self, audio: AudioFile) -> AudioFile:
        raise NotImplementedError

    def _failed_result(self, audio: AudioFile, exc: Exception) -> AudioFile:
        raise NotImplementedError

    def _run_batch(self, items: list[AudioFile], max_workers: int) -> tuple[list[AudioFile], bool]:
        total = len(items)
        results: list[AudioFile] = []
        pending: list[AudioFile] = []
        was_cancelled = False
        executor = ThreadPoolExecutor(max_workers=max_workers)
        try:
            future_map = {executor.submit(self._process, audio): audio for audio in items}
            for done, future in enumerate(as_completed(future_map), start=1):
                audio = future_map[future]
                try:
                    result = future.result()
                except TaskCancelled:
                    was_cancelled = True
                    break
                except Exception as exc:
                    result = self._failed_result(audio, exc)
                results.append(result)
                pending.append(result)
                if self.is_cancelled():
                    was_cancelled = True
                    break
                if self._progress_due(done, total):
                    self.progress.emit(done, total, pending)
                    pending = []
        finally:
            # On cancel: queued jobs are dropped, running ffmpeg processes are
            # killed by the cancel event, and their temp files are removed.
            executor.shutdown(wait=True, cancel_futures=True)
        if pending:
            self.progress.emit(len(results), total, pending)
        return results, was_cancelled


class ConvertWorker(_BatchWorker):
    def __init__(self, files: list[AudioFile], workers: int, overwrite: bool):
        super().__init__(files, workers)
        self.overwrite = overwrite
        self.ffmpeg = ""

    def _process(self, audio: AudioFile) -> AudioFile:
        return convert_audio(audio, self.overwrite, self.ffmpeg, self._cancel_event)

    def _failed_result(self, audio: AudioFile, exc: Exception) -> AudioFile:
        audio.status = "Failed"
        audio.message = str(exc)
        return audio

    @pyqtSlot()
    def run(self) -> None:
        try:
            _ffprobe, self.ffmpeg = require_tools()
            convertable = [audio for audio in self.files if audio.status != "Probe failed"]
            total = len(convertable)
            self.log.emit(f"ffmpeg: {self.ffmpeg}")
            if total == 0:
                self.finished.emit([])
                return

            max_workers = min(max(1, self.workers), MAX_FFMPEG_WORKERS, total)
            self.log.emit(
                f"Convert workers: {max_workers}, files: {total}, "
                f"requested workers: {self.workers}, overwrite: {self.overwrite}"
            )
            results, was_cancelled = self._run_batch(convertable, max_workers)

            status_counter = Counter(result.status for result in results)
            self.log.emit(
                "Convert summary: "
                f"converted={status_counter['Converted']}, "
                f"skipped={status_counter['Skipped']}, "
                f"failed={status_counter['Failed']}"
                + (f", not started={total - len(results)}" if was_cancelled else "")
            )
            if was_cancelled:
                self.cancelled.emit(results)
            else:
                self.finished.emit(results)
        except Exception as exc:
            self.failed.emit(str(exc))


class DeleteWorker(_BatchWorker):
    def _process(self, audio: AudioFile) -> AudioFile:
        if self.is_cancelled():
            raise TaskCancelled("Cancelled")
        if not audio.output_path.is_file():
            audio.status = "Delete skipped"
            audio.message = "Matching opus output does not exist"
        elif not audio.source_path.is_file():
            audio.status = "Delete skipped"
            audio.message = "Source file already missing"
        else:
            delete_file(audio.source_path)
            audio.status = "Deleted source"
            audio.message = "Source removed after opus check"
        return audio

    def _failed_result(self, audio: AudioFile, exc: Exception) -> AudioFile:
        audio.status = "Delete failed"
        audio.message = str(exc)
        return audio

    @pyqtSlot()
    def run(self) -> None:
        try:
            deletable = [
                audio for audio in self.files
                if audio.source_path.suffix.lower() in SOURCE_DELETE_EXTENSIONS
            ]
            total = len(deletable)
            if total == 0:
                self.log.emit("Delete check: no FLAC/MP3 files in the current table.")
                self.finished.emit([])
                return

            max_workers = min(max(1, self.workers), 16, total)
            self.log.emit(f"Delete check started. Candidates: {total}, workers: {max_workers}")
            self.log.emit("Delete rule: source is removed only when the matching .opus output exists.")
            results, was_cancelled = self._run_batch(deletable, max_workers)

            status_counter = Counter(result.status for result in results)
            self.log.emit(
                "Delete summary: "
                f"deleted={status_counter['Deleted source']}, "
                f"skipped={status_counter['Delete skipped']}, "
                f"failed={status_counter['Delete failed']}"
            )
            if was_cancelled:
                self.cancelled.emit(results)
            else:
                self.finished.emit(results)
        except Exception as exc:
            self.failed.emit(str(exc))
