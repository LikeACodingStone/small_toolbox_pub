"""Main window: one tab per tool page.

* Opus Resampler: scan a folder, convert/resample to Opus, delete sources.
* Music Filter:   move/convert a whole folder into a 48 kHz Opus library with tags.
"""

from __future__ import annotations

from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (
    QAction,
    QApplication,
    QMainWindow,
    QMessageBox,
    QStatusBar,
    QTabWidget,
)

from .config import load_ui_config
from .filter_page import FilterPage
from .resampler_page import ResamplerPage
from .style import build_app_style


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Music Resampler Qt")
        self.ui_config = load_ui_config()
        # Application-wide, so pages measure the right font while being built.
        ui_font = QFont(QApplication.font())
        ui_font.setPointSize(self.ui_config.font_size)
        QApplication.setFont(ui_font)
        self.setStyleSheet(build_app_style(self.ui_config.font_size))
        self._closing = False

        self.resampler = ResamplerPage(self.ui_config)
        self.filter = FilterPage(self.ui_config)
        self.pages = (self.filter, self.resampler)  # tab order, left to right

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        for page in self.pages:
            self.tabs.addTab(page, page.title)
            page.status_message.connect(lambda text: self.statusBar().showMessage(text, 5000))
            page.task_stopped.connect(self._on_task_stopped)
        self.tabs.setTabToolTip(
            self.tabs.indexOf(self.filter), "Move/convert a whole folder into a 48 kHz Opus library with tags"
        )
        self.tabs.setTabToolTip(
            self.tabs.indexOf(self.resampler), "Scan a folder, convert or resample to Opus, delete converted sources"
        )
        self.setCentralWidget(self.tabs)

        self.setStatusBar(QStatusBar())
        self._create_menu()
        self._fit_to_screen()
        self.resampler.set_initial_log_height(self.height())

    def _fit_to_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            self.resize(1360, 820)
            return
        available = screen.availableGeometry()
        # Use most of the screen: the resampler table has many columns.
        width = int(available.width() * 0.9)
        height = int(available.height() * 0.9)
        self.resize(max(width, self.minimumSizeHint().width()), height)
        frame = self.frameGeometry()
        frame.moveCenter(available.center())
        self.move(frame.topLeft())

    def _create_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        self.open_action = QAction("&Open Folder...", self)
        self.open_action.setShortcut("Ctrl+O")
        self.open_action.triggered.connect(self._open_folder)
        file_menu.addAction(self.open_action)
        file_menu.addSeparator()
        exit_action = QAction("E&xit", self)
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        view_menu = self.menuBar().addMenu("&View")
        for index, page in enumerate(self.pages):
            action = QAction(page.title, self)
            action.setShortcut(f"Ctrl+{index + 1}")
            action.triggered.connect(lambda _=False, i=index: self.tabs.setCurrentIndex(i))
            view_menu.addAction(action)

    def _open_folder(self) -> None:
        self.tabs.setCurrentWidget(self.resampler)
        if not self.resampler.is_busy():
            self.resampler.choose_folder()

    def _busy_pages(self) -> list:
        return [page for page in self.pages if page.is_busy()]

    def _on_task_stopped(self) -> None:
        if self._closing and not self._busy_pages():
            self.close()

    def closeEvent(self, event) -> None:
        busy = self._busy_pages()
        if busy:
            if not self._closing:
                names = ", ".join(page.title for page in busy)
                answer = QMessageBox.question(
                    self,
                    "Task running",
                    f"A task is still running ({names}).\n"
                    "Stop it and exit? Unfinished outputs are removed and their sources are kept.",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if answer != QMessageBox.Yes:
                    event.ignore()
                    return
                self._closing = True
                for page in busy:
                    page.stop_for_close()
            # The window closes itself once every task has stopped.
            event.ignore()
            return
        event.accept()
