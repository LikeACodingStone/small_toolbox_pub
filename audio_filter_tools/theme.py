"""Colours and the Qt style sheet (see docs/design/song_sync_redesign.svg)."""

ACCENT = "#2f6fed"
ACCENT_SOFT = "#e7efff"
SIDE_B = "#d98a1c"
SIDE_B_SOFT = "#fdf1de"
DIFF = "#7a4fd6"
DIFF_SOFT = "#f0eafd"
MOVE = "#0e8a8a"
MOVE_SOFT = "#e0f4f4"
OK = "#1f9d61"
ERROR = "#c23b3b"
ERROR_SOFT = "#fdf0f0"
TEXT = "#1d2433"
MUTED = "#6b7385"
BORDER = "#dfe3ea"
BACKGROUND = "#f7f8fa"
MONO = 'Consolas, "DejaVu Sans Mono", "Courier New", monospace'

# (text colour, background) per table group and per folder kind.
GROUP_COLORS = {
    "a": (ACCENT, ACCENT_SOFT),
    "b": (SIDE_B, SIDE_B_SOFT),
    "diff": (DIFF, DIFF_SOFT),
    "move": (MOVE, MOVE_SOFT),  # Folder structure mode: on B, in another folder
    "changed": (DIFF, DIFF_SOFT),  # Folder structure mode: same place, different file
}
KIND_COLORS = {"adb": (ACCENT, ACCENT_SOFT), "network": ("#b06d0c", SIDE_B_SOFT), "local": ("#4b5563", "#e9edf3")}

# Buttons only get padding, never fixed widths, so Qt sizes them to their text.
APP_QSS = f"""
QWidget {{
    font-size: 14px;
    color: {TEXT};
}}
QMainWindow, QWidget#Root, QDialog {{
    background: {BACKGROUND};
}}
QWidget#Page {{
    background: transparent;
}}
QFrame#Card {{
    background: #ffffff;
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QFrame#Card QLabel, QFrame#Tile QLabel {{
    background: transparent;
}}
QLabel#AppTitle {{
    font-size: 22px;
    font-weight: 700;
}}
QLabel#CardTitle {{
    font-size: 15px;
    font-weight: 700;
}}
QLabel#Chip {{
    background: #e9edf3;
    color: {MUTED};
    border-radius: 11px;
    padding: 2px 10px;
    font-size: 12px;
}}
QLabel#Muted {{
    color: {MUTED};
}}
QLabel#Small {{
    color: {MUTED};
    font-size: 12px;
}}
QLineEdit, QComboBox, QPlainTextEdit#TabLog {{
    background: #ffffff;
    border: 1px solid #cfd5df;
    border-radius: 7px;
    padding: 6px 10px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus, QComboBox:focus {{
    border-color: {ACCENT};
}}
QLineEdit:disabled {{
    color: {MUTED};
    background: #f4f5f8;
}}
QLineEdit#PathEdit {{
    font-family: {MONO};
    font-size: 13px;
}}
QPlainTextEdit#TabLog {{
    font-family: {MONO};
    font-size: 12px;
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QPushButton {{
    background: #ffffff;
    border: 1px solid #cfd5df;
    border-radius: 8px;
    padding: 7px 16px;
}}
QPushButton:hover {{
    background: #f1f4f9;
}}
QPushButton:disabled {{
    color: #a3aab8;
    background: #f4f5f8;
    border-color: #e3e6ec;
}}
QPushButton#Primary {{
    background: {ACCENT};
    color: #ffffff;
    border: 1px solid {ACCENT};
    font-weight: 700;
}}
QPushButton#Primary:hover {{
    background: #255fd6;
}}
QPushButton#Primary:disabled {{
    background: #a9c0f3;
    border-color: #a9c0f3;
    color: #eef3fd;
}}
QPushButton#Danger {{
    color: {ERROR};
    border-color: #e3a5a5;
}}
QPushButton#Danger:hover {{
    background: {ERROR_SOFT};
}}
QPushButton#DangerSoft {{
    background: {ERROR_SOFT};
    color: {ERROR};
    border-color: #e3a5a5;
    font-weight: 700;
}}
QPushButton::menu-indicator {{
    image: none;
    width: 0px;
}}
QPushButton#Swap {{
    border-radius: 19px;
    padding: 0px;
    min-width: 38px;
    max-width: 38px;
    min-height: 38px;
    max-height: 38px;
    font-size: 17px;
}}
QTabWidget::pane {{
    border: none;
    top: 10px;
}}
QTabBar::tab {{
    background: #e4e8ee;
    color: {MUTED};
    padding: 7px 22px;
    border: none;
}}
QTabBar::tab:first {{
    border-top-left-radius: 9px;
    border-bottom-left-radius: 9px;
}}
QTabBar::tab:last {{
    border-top-right-radius: 9px;
    border-bottom-right-radius: 9px;
}}
QTabBar::tab:selected {{
    background: #ffffff;
    color: {TEXT};
    font-weight: 700;
}}
QFrame#Tile {{
    background: #ffffff;
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QFrame#Tile[selected="true"] {{
    border: 2px solid {ACCENT};
}}
QLabel#TileNumber {{
    font-size: 26px;
    font-weight: 700;
}}
QTableView {{
    background: #ffffff;
    border: 1px solid {BORDER};
    border-radius: 10px;
    gridline-color: transparent;
    selection-background-color: #eef3fd;
    selection-color: {TEXT};
}}
QHeaderView::section {{
    background: #f1f3f7;
    color: {MUTED};
    font-size: 12px;
    font-weight: 700;
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 6px 8px;
}}
QProgressBar {{
    background: #e4e8ee;
    border: none;
    border-radius: 5px;
    min-height: 10px;
    max-height: 10px;
}}
QProgressBar::chunk {{
    background: {ACCENT};
    border-radius: 5px;
}}
QFrame#LogDrawer {{
    background: #1f2430;
    border-radius: 10px;
}}
QFrame#LogDrawer QLabel {{
    background: transparent;
}}
QPlainTextEdit#LogView {{
    background: #1f2430;
    color: #c9cfdb;
    border: none;
    font-family: {MONO};
    font-size: 12px;
}}
QPushButton#LogButton {{
    background: transparent;
    border: none;
    color: #c9cfdb;
    padding: 2px 10px;
    font-size: 12px;
    font-weight: 700;
}}
QPushButton#LogButton:checked {{
    background: #394150;
    border-radius: 9px;
    color: #e6e9ef;
}}
QPushButton#LogLink {{
    background: transparent;
    border: none;
    color: #8fb4ff;
    padding: 2px 4px;
    font-size: 12px;
}}
QPushButton#LogLink:hover {{
    text-decoration: underline;
}}
QCheckBox {{
    spacing: 8px;
}}
QToolTip {{
    background: #1f2430;
    color: #e6e9ef;
    border: none;
    padding: 6px;
}}
"""
