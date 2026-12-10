import sys

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

from app.main_window import MainWindow


def main() -> int:
    if sys.argv[1:2] == ["filter"]:
        from app.filter_cli import main as filter_main
        return filter_main(sys.argv[2:])

    # Scale padding and widget sizes together with fonts on high-DPI screens;
    # otherwise large fonts overflow fixed-pixel controls and text gets cut off.
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName("Music Resampler Qt")
    window = MainWindow()
    window.show()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
