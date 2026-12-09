"""Run long work (scans, copies, merges) on a worker thread so the window stays responsive.

The worker never touches widgets: everything it reports goes through JobBridge
signals, which Qt delivers on the GUI thread.
"""
import logging
import threading
from typing import Callable

from PyQt5.QtCore import QObject, pyqtSignal

from .control import Cancelled, JobControl

LOGGER = logging.getLogger(__name__)

LEVELS = {"info": logging.INFO, "ok": logging.INFO, "warn": logging.WARNING, "error": logging.ERROR}


class JobBridge(QObject):
    log = pyqtSignal(str, str)  # message, level ("info", "ok", "warn", "error")
    phase = pyqtSignal(str)  # what the job is doing now
    progress = pyqtSignal(int, int)  # done, total (total 0 = unknown)
    item = pyqtSignal(object, str, str)  # record, state, error
    finished = pyqtSignal(object)
    failed = pyqtSignal(object)
    cancelled = pyqtSignal()


class JobContext:
    """Handed to the job function; safe to use from the worker thread."""

    def __init__(self, bridge: JobBridge, control: JobControl):
        self.bridge = bridge
        self.control = control

    def log(self, message: str, level: str = "info") -> None:
        """Write to logs/app.log and show in the log drawer."""
        LOGGER.log(LEVELS.get(level, logging.INFO), message)
        self.bridge.log.emit(message, level)

    def ui(self, message: str) -> None:
        """Show in the log drawer only (the caller already logged it to file)."""
        self.bridge.log.emit(message, "info")

    def phase(self, text: str) -> None:
        self.bridge.phase.emit(text)

    def progress(self, done: int, total: int) -> None:
        self.bridge.progress.emit(done, total)

    def item(self, record, state: str, error: str) -> None:
        self.bridge.item.emit(record, state, error)

    def check(self) -> None:
        self.control.checkpoint()


def start_job(func: Callable[[JobContext], object], bridge: JobBridge, control: JobControl) -> threading.Thread:
    context = JobContext(bridge, control)

    def main() -> None:
        try:
            result = func(context)
        except Cancelled:
            LOGGER.info("Job cancelled")
            bridge.cancelled.emit()
            return
        except Exception as exc:
            LOGGER.exception("Job failed")
            bridge.failed.emit(exc)
            return
        bridge.finished.emit(result)

    # daemon: closing the window must not wait for a copy that is still running.
    thread = threading.Thread(target=main, name="aft-job", daemon=True)
    thread.start()
    return thread
