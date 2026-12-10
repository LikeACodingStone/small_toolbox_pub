from __future__ import annotations

from pathlib import Path


APP_STYLE_TEMPLATE = """
QMainWindow, QWidget {
    background-color: #f3f7ff;
    color: #1f2937;
    font-size: __FONT_SIZE__pt;
}

QToolBar {
    background-color: #dbeafe;
    border-bottom: 1px solid #93c5fd;
    spacing: 8px;
}

QLabel, QCheckBox, QComboBox, QSpinBox {
    color: #1e3a8a;
}

QPushButton {
    background-color: #2563eb;
    color: white;
    border: none;
    border-radius: 8px;
    padding: 10px 18px;
}

QPushButton:hover {
    background-color: #1d4ed8;
}

QPushButton:pressed {
    background-color: #1e40af;
}

QPushButton:disabled {
    background-color: #94a3b8;
    color: #e2e8f0;
}

QComboBox, QSpinBox, QPlainTextEdit {
    background-color: #ffffff;
    border: 1px solid #93c5fd;
    border-radius: 6px;
}

QComboBox, QSpinBox {
    padding: 4px 8px;
    min-height: 1.4em;
}

QComboBox {
    padding-right: 28px;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 24px;
    border: none;
}

QSpinBox {
    padding-right: 28px;
}

QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border;
    width: 24px;
    border-left: 1px solid #93c5fd;
    background-color: #eff6ff;
}

QSpinBox::up-button {
    subcontrol-position: top right;
    border-top-right-radius: 6px;
}

QSpinBox::down-button {
    subcontrol-position: bottom right;
    border-bottom-right-radius: 6px;
}

QComboBox::down-arrow, QSpinBox::down-arrow {
    image: url(__ICON_DIR__/arrow_down.svg);
    width: 12px;
    height: 8px;
}

QSpinBox::up-arrow {
    image: url(__ICON_DIR__/arrow_up.svg);
    width: 12px;
    height: 8px;
}

QPlainTextEdit {
    padding: 4px;
}

QLabel#folderLabel {
    color: #475569;
}

QTabWidget::pane {
    border: none;
    border-top: 1px solid #93c5fd;
}

QTabBar::tab {
    background-color: #dbeafe;
    color: #1e3a8a;
    border: 1px solid #93c5fd;
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 8px 24px;
    margin-right: 4px;
}

QTabBar::tab:selected {
    background-color: #1e40af;
    color: white;
}

QTabBar::tab:hover:!selected {
    background-color: #bfdbfe;
}

QGroupBox {
    border: 1px solid #93c5fd;
    border-radius: 8px;
    margin-top: 1.2em;
    padding: 8px;
    font-weight: bold;
    color: #1e3a8a;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
}

QLineEdit {
    background-color: #ffffff;
    border: 1px solid #93c5fd;
    border-radius: 6px;
    padding: 4px 8px;
    min-height: 1.4em;
}

QLineEdit:disabled {
    background-color: #e2e8f0;
    color: #64748b;
}

QPushButton#secondary {
    background-color: #dbeafe;
    color: #1e3a8a;
    border: 1px solid #93c5fd;
}

QPushButton#secondary:hover {
    background-color: #bfdbfe;
}

QPushButton#danger {
    background-color: #dc2626;
}

QPushButton#danger:hover {
    background-color: #b91c1c;
}

QPushButton#danger:disabled {
    background-color: #94a3b8;
}

QLabel#fixedFormat {
    background-color: #dbeafe;
    border-radius: 6px;
    padding: 4px 10px;
    font-weight: bold;
}

QLabel#pill {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 10px;
    padding: 2px 10px;
}

QLabel#warning {
    color: #dc2626;
}

QLabel#statusLine, QLabel#tileLabel {
    color: #475569;
}

QFrame#tile {
    background-color: #ffffff;
    border: 1px solid #bfdbfe;
    border-radius: 8px;
}

QFrame#tile QLabel {
    background: transparent;
}

QTableView {
    background-color: #ffffff;
    alternate-background-color: #eff6ff;
    gridline-color: #bfdbfe;
    selection-background-color: #bfdbfe;
    selection-color: #111827;
}

QHeaderView::section {
    background-color: #1e40af;
    color: white;
    padding: 6px 8px;
    border: 1px solid #1d4ed8;
}

QProgressBar {
    background-color: #dbeafe;
    border: 1px solid #93c5fd;
    border-radius: 8px;
    color: #1e3a8a;
    text-align: center;
}

QProgressBar::chunk {
    background-color: #22c55e;
    border-radius: 8px;
}

QStatusBar {
    background-color: #dbeafe;
    color: #1e3a8a;
}
"""


ICON_DIR = Path(__file__).resolve().parent / "icons"


def build_app_style(font_size: int) -> str:
    return (
        APP_STYLE_TEMPLATE
        .replace("__FONT_SIZE__", str(font_size))
        .replace("__ICON_DIR__", ICON_DIR.as_posix())
    )
