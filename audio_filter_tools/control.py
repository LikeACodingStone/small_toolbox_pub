"""Pause / cancel control shared between the UI and background jobs (no Qt here)."""
import threading


class Cancelled(Exception):
    """Raised inside a job when the user pressed Cancel."""


class JobControl:
    def __init__(self) -> None:
        self._running = threading.Event()
        self._running.set()
        self._cancelled = threading.Event()

    @property
    def paused(self) -> bool:
        return not self._running.is_set()

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def pause(self) -> None:
        self._running.clear()

    def resume(self) -> None:
        self._running.set()

    def cancel(self) -> None:
        self._cancelled.set()
        self._running.set()

    def checkpoint(self) -> None:
        """Call between steps: waits while paused, raises Cancelled when cancelled."""
        while not self._running.wait(0.2):
            pass
        if self._cancelled.is_set():
            raise Cancelled()
