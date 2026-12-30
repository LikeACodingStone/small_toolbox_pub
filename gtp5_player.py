"""Guitar Pro player: PyQt5 window around the alphaTab score view and synthesizer."""
from __future__ import annotations

import base64
import functools
import json
import math
import os
import signal
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PyQt5.QtCore import QPointF, QRectF, QSettings, Qt, QTimer, QUrl
from PyQt5.QtGui import QColor, QKeySequence, QPainter
from PyQt5.QtWebEngineWidgets import QWebEngineSettings, QWebEngineView
from PyQt5.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QScrollArea, QShortcut, QSlider,
    QSplitter, QVBoxLayout, QWidget,
)

BASE = Path(__file__).resolve().parent
WEB = BASE / "web"
EXTENSIONS = (".gp", ".gp3", ".gp4", ".gp5", ".gpx")
ENCODINGS = [
    ("UTF-8", "utf-8"), ("Chinese (GBK)", "gb18030"), ("Chinese (Big5)", "big5"),
    ("Japanese", "shift_jis"), ("Cyrillic", "windows-1251"), ("Western", "windows-1252"),
]

# Metronome rhythms: where in the beat the small click between two beats falls.
RHYTHMS = {"Standard": 1 / 2, "Blues": 2 / 3}
DEFAULT_BPM = 120  # metronome at 100% speed when no song is open

# Colors: green = play, red = stop, blue = open, amber = time, purple = practice options.
STYLE = """
QMainWindow, QWidget#central { background: #1e2230; }
QWidget { font-size: 16px; color: #e8ecf5; }
QFrame#toolbar, QFrame#panel { background: #282d3f; border-radius: 10px; }

QPushButton { background: #3a4159; border: none; border-radius: 8px; padding: 9px 16px;
              font-weight: bold; }
QPushButton:hover { background: #4a5270; }
QPushButton:disabled { background: #343a4d; color: #737b92; }
QPushButton#openFile { background: #2f7de1; color: white; }
QPushButton#openFile:hover { background: #4a92ee; }
QPushButton#openFolder { background: #0f9d94; color: white; }
QPushButton#openFolder:hover { background: #17b5ab; }
QPushButton#delete { background: #a8324a; color: white; }
QPushButton#delete:hover { background: #c43f5a; }
QPushButton#delete:disabled { background: #343a4d; color: #737b92; }
QPushButton#play { background: #2fa860; color: white; font-size: 19px; }
QPushButton#play:hover { background: #3cc273; }
QPushButton#play[playing="true"] { background: #e08a1e; }
QPushButton#stop { background: #d64550; color: white; font-size: 19px; }
QPushButton#stop:hover { background: #e85d67; }
QPushButton#play:disabled, QPushButton#stop:disabled { background: #343a4d; color: #737b92; }
QPushButton#track { text-align: left; padding: 7px 10px; color: #a9d1ff; }
QPushButton#track:checked { background: #2f7de1; color: white; }
QPushButton#mute, QPushButton#solo { padding: 7px 0; }
QPushButton#mute:checked { background: #e08a1e; color: white; }
QPushButton#solo:checked { background: #f2cf3d; color: #1e2230; }

QFrame#card { background: #1e2230; border-radius: 10px; }
QPushButton#small { padding: 6px 10px; }
QPushButton#timerStart { background: #2fa860; color: white; padding: 7px 0; }
QPushButton#timerStart:hover { background: #3cc273; }
QPushButton#rhythm { padding: 7px 4px; }
QPushButton#rhythm:checked { background: #6b4bb5; color: white; }
QLabel#clock { color: #ffc857; font-size: 34px; font-weight: bold; }
QLabel#bpm { color: #ffc857; font-size: 26px; font-weight: bold; }
QLabel#hint { color: #b9c0d4; font-size: 13px; }

QLabel#time { color: #ffc857; font-size: 24px; font-weight: bold; padding: 0 8px; }
QLabel#caption { color: #8fd3ff; font-weight: bold; }
QLabel#value { color: #ffc857; font-weight: bold; }
QLabel#title { color: #ffc857; font-size: 21px; font-weight: bold; }
QLabel#artist { color: #b9c0d4; }
QLabel#heading { color: #7ee2a8; font-size: 18px; font-weight: bold; }

QCheckBox { color: #d3b8ff; font-weight: bold; spacing: 8px; padding: 6px 10px;
            border-radius: 8px; }
QCheckBox:checked { background: #6b4bb5; color: white; }
QCheckBox::indicator { width: 18px; height: 18px; border: 2px solid #d3b8ff;
                       border-radius: 5px; }
QCheckBox::indicator:checked { background: #f2cf3d; border-color: white; }

QCheckBox:disabled { color: #737b92; }
QCheckBox::indicator:disabled { border-color: #737b92; }

QSlider { min-height: 24px; }
QSlider::groove:horizontal { height: 6px; background: #454d68; border-radius: 3px; }
QSlider::sub-page:horizontal { background: #4fb3ff; border-radius: 3px; }
QSlider::handle:horizontal { width: 16px; margin: -6px 0; border-radius: 8px;
                             background: #ffc857; }

QComboBox, QLineEdit { background: #1e2230; border: 2px solid #454d68; border-radius: 8px;
                       padding: 6px 10px; }
QComboBox:focus, QLineEdit:focus { border-color: #4fb3ff; }
QComboBox QAbstractItemView { background: #282d3f; selection-background-color: #2f7de1; }
QListWidget { background: #1e2230; border: none; border-radius: 8px; outline: none; }
QListWidget::item { padding: 8px; }
QListWidget::item:hover { background: #343b54; }
QListWidget::item:selected { background: #2f7de1; color: white; }
QScrollArea, QWidget#tracks { background: transparent; border: none; }
QSplitter::handle { background: transparent; width: 8px; height: 8px; }
QStatusBar { color: #b9c0d4; }

/* File and folder windows, and message boxes: dark, so the light text stays readable. */
QDialog { background: #282d3f; }
QFileDialog QTreeView, QFileDialog QListView {
    background: #151824; alternate-background-color: #1e2230; color: #ffffff;
    border: 2px solid #454d68; border-radius: 6px; outline: none; }
QFileDialog QTreeView::item, QFileDialog QListView::item { padding: 6px 4px; }
QFileDialog QTreeView::item:hover, QFileDialog QListView::item:hover { background: #3a4159; }
QFileDialog QTreeView::item:selected, QFileDialog QListView::item:selected {
    background: #2f7de1; color: #ffffff; }
QFileDialog QTreeView::item:disabled, QFileDialog QListView::item:disabled { color: #aab2c8; }
QHeaderView { background: #3a4159; border: none; }
QHeaderView::section { background: #3a4159; color: #8fd3ff; font-weight: bold;
                       border: none; border-right: 1px solid #282d3f; padding: 6px 8px; }
QToolButton { background: #3a4159; border: none; border-radius: 6px; padding: 6px; }
QToolButton:hover { background: #4a5270; }
QToolButton:disabled { background: #30364a; }
QMenu { background: #282d3f; border: 1px solid #454d68; }
QMenu::item { padding: 6px 20px; }
QMenu::item:selected { background: #2f7de1; }
QScrollBar:vertical { background: #1e2230; width: 14px; margin: 0; }
QScrollBar:horizontal { background: #1e2230; height: 14px; margin: 0; }
QScrollBar::handle { background: #5a6488; border-radius: 6px; min-height: 30px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QToolTip { background: #fff3c4; color: #222; border: none; padding: 4px; }
"""


def find_songs(folder: Path, depth: int = 6, limit: int = 5000) -> list[Path]:
    """Guitar Pro files under folder, sorted by relative path."""
    songs: list[Path] = []
    for root, folders, files in os.walk(folder):
        if len(Path(root).relative_to(folder).parts) >= depth:
            folders.clear()
        folders[:] = [name for name in folders if not name.startswith(".")]
        songs += [Path(root) / name for name in files if name.lower().endswith(EXTENSIONS)]
        if len(songs) >= limit:
            break
    return sorted(songs[:limit], key=lambda path: str(path.relative_to(folder)).lower())


class QuietHandler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".woff2": "font/woff2"}

    def log_message(self, *args):
        pass


def start_server() -> ThreadingHTTPServer:
    """Serve web/ on localhost; alphaTab's workers cannot load from file://."""
    handler = functools.partial(QuietHandler, directory=str(WEB))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def format_time(milliseconds: float) -> str:
    minutes, seconds = divmod(int(milliseconds / 1000), 60)
    return f"{minutes}:{seconds:02d}"


def named(widget, name: str):
    """Give a widget the name that STYLE selects it by."""
    widget.setObjectName(name)
    return widget


def slider(low: int, high: int, value: int, width: int = 110) -> QSlider:
    widget = QSlider(Qt.Horizontal)
    widget.setRange(low, high)
    widget.setValue(value)
    widget.setFixedWidth(width)
    return widget


class Beats(QWidget):
    """The four beats of a bar and the small clicks between them, lit as they sound."""

    def __init__(self):
        super().__init__()
        self.offbeat = 1 / 2
        self.step = -1  # 0-7: beats are even, small clicks odd; -1 = silent
        self.setFixedHeight(40)

    def show_step(self, step: int):
        if step != self.step:
            self.step = step
            self.update()

    def set_offbeat(self, offbeat: float):
        self.offbeat = offbeat
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        font = painter.font()
        font.setPixelSize(14)
        font.setBold(True)
        painter.setFont(font)
        width = self.width() / 4
        for beat in range(4):
            x, y = width * beat + 16, self.height() / 2
            lit = self.step == beat * 2
            color = "#ffc857" if lit else "#e08a1e" if beat == 0 else "#4fb3ff"
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(color))
            radius = 14 if lit else 11
            painter.drawEllipse(QPointF(x, y), radius, radius)
            painter.setPen(QColor("#1e2230"))
            painter.drawText(QRectF(x - 12, y - 12, 24, 24), Qt.AlignCenter, str(beat + 1))
            lit = self.step == beat * 2 + 1
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#ffc857" if lit else "#737b92"))
            radius = 7 if lit else 5
            painter.drawEllipse(QPointF(x + width * self.offbeat, y), radius, radius)


class Player(QMainWindow):
    def __init__(self, song: Path | None = None):
        super().__init__()
        self.settings = QSettings(QSettings.IniFormat, QSettings.UserScope,
                                  "small_toolbox", "Audio08_Gtp5Player")
        self.song: Path | None = None
        self.tempo = 0
        self.page_ready = False
        self.sounds_ready = False
        self.song_playing = False
        self.clicking = False  # the practice metronome is running
        self.timer_minutes = 5
        self.timer_left = 300.0  # seconds, while the countdown is not running
        self.timer_end: float | None = None  # time.monotonic() at zero, while it is
        last = self.settings.value("song", "", str)
        self.pending = song or (Path(last) if last and Path(last).is_file() else None)

        self.setWindowTitle("GTP5 Player")
        self.setAcceptDrops(True)
        self.resize(1360, 860)
        self._build_ui()
        self._restore()

        self.server = start_server()
        self.view.loadFinished.connect(self._page_loaded)
        self.view.load(QUrl(f"http://127.0.0.1:{self.server.server_port}/score.html"))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll)
        self.timer.start(200)

    # ---- layout -------------------------------------------------------
    def _build_ui(self):
        open_file = named(QPushButton("📄 Open file…"), "openFile")
        open_file.clicked.connect(self.choose_file)
        open_folder = named(QPushButton("📁 Open folder…"), "openFolder")
        open_folder.clicked.connect(self.choose_folder)
        self.delete_button = named(QPushButton("❌ Delete…"), "delete")
        self.delete_button.setToolTip("Delete the song selected in My songs")
        self.delete_button.setEnabled(False)
        self.delete_button.clicked.connect(self.delete_song)
        self.play_button = named(QPushButton("▶ Play"), "play")
        self.play_button.setToolTip("Space")
        self.play_button.setMinimumWidth(130)
        self.play_button.clicked.connect(self.play_pause)
        self.stop_button = named(QPushButton("■ Stop"), "stop")
        self.stop_button.clicked.connect(self.stop)
        self.time_label = named(QLabel("0:00 / 0:00"), "time")
        self.speed = slider(25, 200, 100, 200)
        self.speed.valueChanged.connect(self._speed_changed)
        self.speed_label = named(QLabel("100%"), "value")
        self.speed_label.setMinimumWidth(160)
        self.loop = QCheckBox("Loop")
        self.loop.setToolTip("Repeat the song or the selected section, and the timer")
        self.metronome = QCheckBox("Click with song")
        self.metronome.setToolTip("Metronome clicks while the song plays")
        self.count_in = QCheckBox("Count-in")
        for box, name in ((self.loop, "loop"), (self.metronome, "metronome"), (self.count_in, "countIn")):
            box.toggled.connect(functools.partial(self.call, name))
        self.volume = slider(0, 200, 100, 140)
        self.volume.valueChanged.connect(lambda value: self.call("volume", value / 100))
        self.zoom = QComboBox()
        for percent in (75, 100, 125, 150):
            self.zoom.addItem(f"{percent}%", percent / 100)
        self.zoom.setCurrentIndex(1)
        self.zoom.currentIndexChanged.connect(lambda _: self.call("zoom", self.zoom.currentData()))
        self.encoding = QComboBox()
        self.encoding.setToolTip("Change this if names or lyrics look garbled")
        for label, value in ENCODINGS:
            self.encoding.addItem(label, value)
        self.encoding.currentIndexChanged.connect(self._encoding_changed)

        def toolbar_row(*widgets):
            row = QHBoxLayout()
            row.setSpacing(12)
            for widget in widgets:
                if widget is None:
                    row.addSpacing(24)
                else:
                    row.addWidget(widget)
            row.addStretch()
            return row

        toolbar = named(QFrame(), "toolbar")
        bar = QVBoxLayout(toolbar)
        top_row = toolbar_row(
            open_file, open_folder, None, self.play_button, self.stop_button, self.time_label, None,
            named(QLabel("Speed"), "caption"), self.speed, self.speed_label)
        top_row.addWidget(self.delete_button)  # far right, away from the other buttons
        bar.addLayout(top_row)
        bar.addLayout(toolbar_row(
            self.loop, self.metronome, self.count_in, None,
            named(QLabel("Volume"), "caption"), self.volume, None,
            named(QLabel("Zoom"), "caption"), self.zoom, None,
            named(QLabel("Text"), "caption"), self.encoding))

        side = named(QFrame(), "panel")
        side_layout = QVBoxLayout(side)
        self.title_label = named(QLabel("No song open"), "title")
        self.artist_label = named(QLabel(), "artist")
        for label in (self.title_label, self.artist_label):
            label.setWordWrap(True)
            label.setTextFormat(Qt.PlainText)
        tracks = named(QWidget(), "tracks")
        self.track_box = QVBoxLayout(tracks)
        self.track_box.setContentsMargins(0, 0, 0, 0)
        self.track_box.setAlignment(Qt.AlignTop)
        track_area = QScrollArea()
        track_area.setWidgetResizable(True)
        track_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        track_area.viewport().setAutoFillBackground(False)
        track_area.setWidget(tracks)
        tracks.setAutoFillBackground(False)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("🔍 Search songs")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._filter_songs)
        self.songs = QListWidget()
        self.songs.itemClicked.connect(lambda item: self.open_song(Path(item.data(Qt.UserRole))))
        self.songs.itemActivated.connect(lambda item: self.open_song(Path(item.data(Qt.UserRole))))
        self.songs.itemSelectionChanged.connect(self._selection_changed)
        library = QWidget()
        library_layout = QVBoxLayout(library)
        library_layout.setContentsMargins(0, 0, 0, 0)
        library_layout.addWidget(self._timer_card())
        library_layout.addWidget(self._metronome_card())
        library_layout.addWidget(named(QLabel("🎵 My songs"), "heading"))
        library_layout.addWidget(self.filter)
        library_layout.addWidget(self.songs, 1)
        lists = QSplitter(Qt.Vertical)
        lists.addWidget(track_area)
        lists.addWidget(library)
        lists.setSizes([150, 520])
        lists.setCollapsible(1, False)
        self.track_area = track_area
        self.tracks_button = named(QPushButton(), "small")
        self.tracks_button.clicked.connect(lambda: self._show_track_list(self.track_area.isHidden()))
        track_heading = QHBoxLayout()
        track_heading.addWidget(named(QLabel("🎸 Tracks"), "heading"))
        track_heading.addStretch()
        track_heading.addWidget(self.tracks_button)
        side_layout.addWidget(self.title_label)
        side_layout.addWidget(self.artist_label)
        side_layout.addLayout(track_heading)
        side_layout.addWidget(lists, 1)

        self.view = QWebEngineView()
        # Keep keyboard focus in the Qt window and let the window receive dropped files.
        self.view.setFocusPolicy(Qt.NoFocus)
        self.view.setAcceptDrops(False)
        self.view.setContextMenuPolicy(Qt.NoContextMenu)
        self.view.settings().setAttribute(QWebEngineSettings.PlaybackRequiresUserGesture, False)

        splitter = QSplitter()
        splitter.addWidget(side)
        splitter.addWidget(self.view)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([360, 1000])

        central = named(QWidget(), "central")
        layout = QVBoxLayout(central)
        layout.addWidget(toolbar)
        layout.addWidget(splitter, 1)
        self.setCentralWidget(central)
        self.statusBar().showMessage("Loading…")
        self._update_controls()

        space = QShortcut(QKeySequence(Qt.Key_Space), self)
        space.setAutoRepeat(False)
        space.activated.connect(self.play_pause)

    def _timer_card(self) -> QFrame:
        card = named(QFrame(), "card")
        row = QHBoxLayout(card)
        row.setContentsMargins(10, 4, 10, 4)
        less, more = named(QPushButton("−"), "small"), named(QPushButton("+"), "small")
        less.setToolTip("One minute less, and start over")
        more.setToolTip("One minute more, and start over")
        less.clicked.connect(lambda: self._set_timer(self.timer_minutes - 1))
        more.clicked.connect(lambda: self._set_timer(self.timer_minutes + 1))
        self.clock = named(QLabel(), "clock")
        self.timer_button = named(QPushButton("▶"), "timerStart")
        self.timer_button.setFixedWidth(46)
        self.timer_button.setToolTip("Start or pause the timer; Loop at the top repeats it")
        self.timer_button.clicked.connect(self._toggle_timer)
        row.addWidget(named(QLabel("⏱ Timer"), "heading"))
        row.addStretch()
        for widget in (less, self.clock, more, self.timer_button):
            row.addWidget(widget)
        return card

    def _metronome_card(self) -> QFrame:
        card = named(QFrame(), "card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(4)
        self.use_metronome = QCheckBox("Use")
        self.use_metronome.toggled.connect(self._use_metronome_toggled)
        self.bpm_label = named(QLabel(), "bpm")
        self.metronome_hint = named(QLabel(), "hint")
        self.beats = Beats()
        top, tempo, rhythms = QHBoxLayout(), QHBoxLayout(), QHBoxLayout()
        top.addWidget(named(QLabel("🥁 Metronome"), "heading"))
        top.addStretch()
        top.addWidget(self.use_metronome)
        tempo.addWidget(self.bpm_label)
        tempo.addWidget(self.metronome_hint, 1)
        self.rhythm_buttons = {}
        for name in RHYTHMS:
            button = named(QPushButton(name), "rhythm")
            button.setCheckable(True)
            button.clicked.connect(functools.partial(self._set_rhythm, name))
            self.rhythm_buttons[name] = button
            rhythms.addWidget(button)
        for row in (top, tempo, rhythms):
            layout.addLayout(row)
        layout.addWidget(self.beats)
        return card

    # ---- talking to the score view -------------------------------------
    def call(self, name, *args, then=None):
        if not self.page_ready:
            return
        script = f"window.player.{name}({', '.join(json.dumps(arg) for arg in args)})"
        if then:
            self.view.page().runJavaScript(script, then)
        else:
            self.view.page().runJavaScript(script)

    def _page_loaded(self, ok):
        if not ok:
            self.statusBar().showMessage("Could not load the score view.")
            return
        self.page_ready = True
        self.call("zoom", self.zoom.currentData())
        self._send_clicks()
        self._update_controls()
        for box, name in ((self.loop, "loop"), (self.metronome, "metronome"), (self.count_in, "countIn")):
            self.call(name, box.isChecked())
        self.statusBar().showMessage("Open a Guitar Pro file to start.")
        if self.pending:
            self.open_song(self.pending)

    def _poll(self):
        self._update_timer()
        self.call("state", then=self._show_state)

    def _show_state(self, state):
        if not state:
            return
        if state["ready"] and not self.sounds_ready and self.song:
            self.sounds_ready = True
            self.statusBar().showMessage(str(self.song))
        self.song_playing = state["playing"]
        self.beats.show_step(state["step"] if self.clicking else -1)
        self._update_controls()
        self.time_label.setText(f"{format_time(state['time'])} / {format_time(state['end'])}")
        if state["error"]:
            self.statusBar().showMessage("Error: " + state["error"])

    def _update_controls(self):
        """Play and Stop run the metronome while it is in use, otherwise the song."""
        use = self.use_metronome.isChecked()
        playable = self.page_ready if use else self.song is not None and self.sounds_ready
        self.play_button.setEnabled(playable)
        self.stop_button.setEnabled(playable)
        playing = self.clicking if use else self.song_playing
        self.play_button.setText("❚❚ Pause" if playing else "▶ Play")
        if self.play_button.property("playing") != playing:
            self.play_button.setProperty("playing", playing)
            self.play_button.style().polish(self.play_button)  # apply the other color
        self.use_metronome.setEnabled(use or not self.song_playing)
        self.metronome_hint.setText("Play and Stop at the top run it" if use else
                                    "Stop the song to use it" if self.song_playing else
                                    "Tick Use, then press Play")

    def play_pause(self):
        if self.use_metronome.isChecked():
            self._set_clicking(not self.clicking)
        else:
            self.call("playPause")

    def stop(self):
        if self.use_metronome.isChecked():
            self._set_clicking(False)
        else:
            self.call("stop")

    # ---- practice metronome -----------------------------------------------
    def _use_metronome_toggled(self, use):
        if use:
            self.call("pause")  # in case the song was started a moment ago
            self.song_playing = False
        self._set_clicking(False)

    def _set_clicking(self, on):
        if on and not self.page_ready:
            return
        self.clicking = on
        self.call("clicksOn", on)
        self.beats.show_step(-1)
        self.timer.setInterval(30 if on else 200)  # the beat lights need quick updates
        self._update_controls()

    def _set_rhythm(self, name):
        for other, button in self.rhythm_buttons.items():
            button.setChecked(other == name)
        self.rhythm = name
        self.settings.setValue("rhythm", name)
        self.beats.set_offbeat(RHYTHMS[name])
        self._send_clicks()

    def _bpm(self) -> int:
        return round((self.tempo or DEFAULT_BPM) * self.speed.value() / 100)

    def _send_clicks(self):
        self.bpm_label.setText(f"{self._bpm()} BPM")
        self.call("clicksSet", self._bpm(), RHYTHMS[self.rhythm])

    # ---- practice timer -----------------------------------------------------
    def _set_timer(self, minutes):
        """Set the length and start over; a running countdown keeps running."""
        self.timer_minutes = min(max(minutes, 1), 99)
        self.settings.setValue("timer", self.timer_minutes)
        self.timer_left = self.timer_minutes * 60.0
        if self.timer_end is not None:
            self.timer_end = time.monotonic() + self.timer_left
        self._show_timer()

    def _toggle_timer(self):
        if self.timer_end is None:
            self.timer_end = time.monotonic() + self.timer_left
        else:
            self.timer_left = max(self.timer_end - time.monotonic(), 0.0)
            self.timer_end = None
        self._show_timer()

    def _update_timer(self):
        if self.timer_end is None:
            return
        now = time.monotonic()
        if now >= self.timer_end:
            self.call("beep")
            length = self.timer_minutes * 60.0
            if self.loop.isChecked():
                self.timer_end = max(self.timer_end + length, now)
                self.statusBar().showMessage("Timer: next round")
            else:
                self.timer_end = None
                self.timer_left = length
                self.statusBar().showMessage("Timer: time is up")
        self._show_timer()

    def _show_timer(self):
        running = self.timer_end is not None
        left = self.timer_end - time.monotonic() if running else self.timer_left
        minutes, seconds = divmod(math.ceil(max(left, 0)), 60)
        self.clock.setText(f"{minutes:02d}:{seconds:02d}")
        self.timer_button.setText("❚❚" if running else "▶")

    # ---- songs ----------------------------------------------------------
    def file_dialog(self, title: str, start: str) -> QFileDialog:
        # Qt's own window, not the system one, so that STYLE applies to it.
        dialog = QFileDialog(self, title, start)
        dialog.setOption(QFileDialog.DontUseNativeDialog, True)
        dialog.setViewMode(QFileDialog.Detail)
        dialog.resize(960, 640)
        return dialog

    def choose_file(self):
        start = str(self.song.parent) if self.song else self.settings.value("folder", str(Path.home()), str)
        patterns = " ".join("*" + e for e in EXTENSIONS)
        dialog = self.file_dialog("Open a Guitar Pro file", start)
        dialog.setFileMode(QFileDialog.ExistingFile)
        dialog.setNameFilters([f"Guitar Pro ({patterns})", "All files (*)"])
        if dialog.exec_():
            self.open_song(Path(dialog.selectedFiles()[0]))

    def choose_folder(self):
        dialog = self.file_dialog("Folder with your songs",
                                  self.settings.value("folder", str(Path.home()), str))
        # Files are listed too (not selectable), to recognise the right folder.
        dialog.setFileMode(QFileDialog.Directory)
        if dialog.exec_():
            self.set_folder(Path(dialog.selectedFiles()[0]), restore=True)

    def set_folder(self, folder: Path, restore: bool = False):
        """List the songs in folder. restore: also those removed from the list before."""
        # Keep the choice even if the folder is missing, e.g. a drive not yet mounted.
        self.settings.setValue("folder", str(folder))
        self.songs.clear()
        if not folder.is_dir():
            self.statusBar().showMessage(f"Folder not found: {folder}")
            return
        if restore:
            self._save_removed({path for path in self._removed() if folder not in Path(path).parents})
        removed = self._removed()
        for path in find_songs(folder):
            if str(path) in removed:
                continue
            item = QListWidgetItem(str(path.relative_to(folder)))
            item.setData(Qt.UserRole, str(path))
            item.setData(Qt.UserRole + 1, str(path.resolve()))  # comparable with self.song
            item.setToolTip(str(path))
            self.songs.addItem(item)
        self._filter_songs()
        self._mark_song()

    def _filter_songs(self):
        text = self.filter.text().lower()
        for row in range(self.songs.count()):
            item = self.songs.item(row)
            item.setHidden(text not in item.text().lower())
        self._selection_changed()

    def _selected_song(self) -> QListWidgetItem | None:
        """The selected list entry, unless the search hides it."""
        return next((item for item in self.songs.selectedItems() if not item.isHidden()), None)

    def _selection_changed(self):
        self.delete_button.setEnabled(self._selected_song() is not None)

    def _removed(self) -> set[str]:
        """Songs removed from the list only; their files are still on the disk."""
        return set(json.loads(self.settings.value("removed", "[]", str)))

    def _save_removed(self, paths: set[str]):
        self.settings.setValue("removed", json.dumps(sorted(paths)))

    def delete_song(self):
        item = self._selected_song()
        if not item:
            return
        path = Path(item.data(Qt.UserRole))
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Delete song")
        box.setTextFormat(Qt.PlainText)
        box.setText(f"Delete this song?\n\n{path}")
        from_disk = QCheckBox("Delete the file from the hard disk (cannot be undone)")
        from_disk.setChecked(True)
        from_disk.setToolTip("Not ticked: only remove it from this list and keep the file")
        box.setCheckBox(from_disk)
        delete = box.addButton("Delete", QMessageBox.DestructiveRole)
        box.setDefaultButton(box.addButton(QMessageBox.Cancel))
        box.exec_()
        if box.clickedButton() is not delete:
            return

        is_open = self.song is not None and path.resolve() == self.song
        if from_disk.isChecked():
            try:
                path.unlink(missing_ok=True)
            except OSError as error:
                self.statusBar().showMessage(f"Could not delete the file: {error}")
                return
            message = f"Deleted from the hard disk: {path}"
        else:
            self._save_removed(self._removed() | {str(path)})
            message = f"Removed from the list, file kept: {path}"
        self.songs.takeItem(self.songs.row(item))
        if is_open:
            self._close_song()
        self._mark_song()  # do not leave the next song selected
        self.statusBar().showMessage(message)

    def _close_song(self):
        self.call("close")
        self.song = None
        self.tempo = 0
        self.settings.remove("song")
        self.title_label.setText("No song open")
        self.artist_label.clear()
        self.setWindowTitle("GTP5 Player")
        self._show_tracks([])
        self._speed_changed(self.speed.value())
        self.song_playing = False
        self._update_controls()

    def _mark_song(self):
        self.songs.clearSelection()
        for row in range(self.songs.count()):
            if self.song and self.songs.item(row).data(Qt.UserRole + 1) == str(self.song):
                self.songs.setCurrentRow(row)

    def open_song(self, path: Path):
        if not self.page_ready:
            self.pending = path
            return
        try:
            data = base64.b64encode(path.read_bytes()).decode("ascii")
        except OSError as error:
            self.statusBar().showMessage(f"Could not read the file: {error}")
            return
        self.call("load", data, self.encoding.currentData(),
                  then=functools.partial(self._song_loaded, path.resolve()))

    def _song_loaded(self, path, result):
        if not result or not result["ok"]:
            reason = result["error"] if result else "no answer"
            self.statusBar().showMessage(f"Could not open {path.name}: {reason}")
            return
        self.song = path
        self.tempo = result["tempo"]
        self.settings.setValue("song", str(path))
        title = result["title"] or path.stem
        self.title_label.setText(title)
        self.artist_label.setText(result["artist"])
        self.setWindowTitle(f"{title} – GTP5 Player")
        self._show_tracks(result["tracks"])
        self._speed_changed(self.speed.value())
        self.sounds_ready = False
        self._update_controls()
        self.statusBar().showMessage("Loading sounds…")
        self._mark_song()

    # ---- tracks ---------------------------------------------------------
    def _show_tracks(self, tracks):
        while self.track_box.count():
            widget = self.track_box.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.track_names = []
        for index, track in enumerate(tracks):
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            name = named(QPushButton(track["name"] or f"Track {index + 1}"), "track")
            name.setCheckable(True)
            name.setChecked(index == 0)
            name.setToolTip("Show this track")
            name.clicked.connect(functools.partial(self.show_track, index))
            layout.addWidget(name, 1)
            for label, method, tip in (("M", "mute", "Mute"), ("S", "solo", "Solo")):
                button = named(QPushButton(label), method)
                button.setCheckable(True)
                button.setChecked(track[method])
                button.setToolTip(tip)
                button.setFixedWidth(38)
                button.toggled.connect(functools.partial(self.call, method, index))
                layout.addWidget(button)
            volume = slider(0, 200, 100, 80)
            volume.setToolTip("Track volume")
            volume.valueChanged.connect(
                lambda value, i=index: self.call("trackVolume", i, value / 100))
            layout.addWidget(volume)
            self.track_names.append(name)
            self.track_box.addWidget(row)

    def _show_track_list(self, visible):
        self.track_area.setVisible(visible)
        self.tracks_button.setText("▾ Hide" if visible else "▸ Show")
        self.settings.setValue("tracks", "shown" if visible else "hidden")

    def show_track(self, index):
        for i, button in enumerate(self.track_names):
            button.setChecked(i == index)
        self.call("show", index)

    # ---- settings -------------------------------------------------------
    def _speed_changed(self, percent):
        self.call("speed", percent / 100)
        bpm = f" ({round(self.tempo * percent / 100)} BPM)" if self.tempo else ""
        self.speed_label.setText(f"{percent}%{bpm}")
        self._send_clicks()

    def _encoding_changed(self):
        self.settings.setValue("encoding", self.encoding.currentData())
        if self.song:
            self.open_song(self.song)

    def _restore(self):
        index = self.encoding.findData(self.settings.value("encoding", "utf-8", str))
        self.encoding.blockSignals(True)
        self.encoding.setCurrentIndex(max(index, 0))
        self.encoding.blockSignals(False)
        index = self.zoom.findText(self.settings.value("zoom", "100%", str))
        self.zoom.setCurrentIndex(index if index >= 0 else 1)
        rhythm = self.settings.value("rhythm", "Standard", str)
        self._set_rhythm(rhythm if rhythm in RHYTHMS else "Standard")
        minutes = self.settings.value("timer", "5", str)
        self._set_timer(int(minutes) if minutes.isdecimal() else 5)
        self._show_track_list(self.settings.value("tracks", "shown", str) != "hidden")
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        folder = self.settings.value("folder", "", str)
        if folder:
            self.set_folder(Path(folder))

    # ---- window events ---------------------------------------------------
    def dragEnterEvent(self, event):
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            if paths[0].is_dir():
                self.set_folder(paths[0], restore=True)
            else:
                self.open_song(paths[0])

    def closeEvent(self, event):
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("zoom", self.zoom.currentText())
        self.timer.stop()
        self.server.shutdown()
        super().closeEvent(event)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    song = Path(argv[0]).expanduser().resolve() if argv else None
    # Qt picks X11 on GNOME, which needs extra system libraries; prefer native Wayland.
    if os.environ.get("WAYLAND_DISPLAY"):
        os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = Player(song)
    # Ctrl+C in the terminal: close normally, so the settings are saved. The window's
    # timer lets Python run this handler while Qt is waiting for events.
    signal.signal(signal.SIGINT, lambda *_: (window.close(), app.quit()))
    window.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
