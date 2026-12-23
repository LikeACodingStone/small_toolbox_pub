"""Windows/Linux music classifier. See run_player.bat and run_player.sh."""
import os
import sys
import time
import shutil
import signal
import socket
import tempfile
from pathlib import Path

# Some xrdp/MATE sessions omit this variable even though the user audio
# server is running. SDL needs it to discover PipeWire's PulseAudio socket.
if sys.platform.startswith('linux') and not os.environ.get('XDG_RUNTIME_DIR'):
    runtime = Path('/run/user') / str(os.getuid())
    if runtime.is_dir() and runtime.stat().st_uid == os.getuid():
        os.environ['XDG_RUNTIME_DIR'] = str(runtime)

os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
import pygame
from mutagen import File as AudioMetadata
from html import escape
from PyQt5.QtCore import Qt, QTimer, QSize, QRectF, QPoint, QSocketNotifier
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen
from PyQt5.QtWidgets import QApplication, QFileDialog, QLabel, QMenu, QPushButton, QTextEdit, QWidget

import lyrics
from library import Library, STYLES

BASE = Path(__file__).resolve().parent
ICONS = BASE / 'Icons'
UI_FONT = 'Segoe UI' if sys.platform == 'win32' else 'DejaVu Sans'


def data_directory():
    if sys.platform == 'win32':
        return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'QMediaClassifier'
    xdg = Path(os.environ.get('XDG_DATA_HOME') or str(Path.home() / '.local' / 'share'))
    if not xdg.is_absolute():
        xdg = Path.home() / '.local' / 'share'
    return xdg / 'QMediaClassifier'


class FittedText(QLabel):
    """One read-only line, vertically centred in its box.

    Text first tightens letter spacing slightly (never below 95 %, so glyphs never touch), then
    shrinks to 8 pt, then elides with "…". Paths drop leading folders first. Hover shows the full text.
    """
    BASE_PT, MIN_PT = 9.0, 8.0

    def __init__(self, parent, path=False, on_click=None):
        super().__init__(parent)
        self.path_mode = path
        self.on_click = on_click
        self.full_text = ''
        if on_click:
            self.setCursor(Qt.PointingHandCursor)
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(False)
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setStyleSheet('QLabel { background:#b0e0e6; border:1px solid #657d85; border-radius:4px; color:#303030; padding:0 5px; }')

    def mousePressEvent(self, event):
        if self.on_click and event.button() == Qt.LeftButton:
            self.on_click()
        else:
            super().mousePressEvent(event)

    def toPlainText(self):
        return self.full_text

    def show_text(self, value):
        self.full_text = str(value)
        self.setToolTip(self.full_text)
        self.fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def fit(self):
        if not hasattr(self, 'full_text'):
            return
        value = self.full_text
        font = QFont(UI_FONT)
        font.setPointSizeF(self.BASE_PT)
        space = max(1, self.contentsRect().width() - 2)
        width = lambda text: QFontMetrics(font).horizontalAdvance(text)
        if self.path_mode:
            shown = value
            while width(shown) > space:
                parts = shown.replace('\\', '/').split('/')
                if len(parts) <= 1:
                    shown = QFontMetrics(font).elidedText(shown, Qt.ElideLeft, space)
                    break
                shown = '/'.join(parts[1:])
        else:
            for spacing in (100, 97.5, 95):
                font.setLetterSpacing(QFont.PercentageSpacing, spacing)
                if width(value) <= space:
                    break
            while width(value) > space and font.pointSizeF() > self.MIN_PT:
                font.setPointSizeF(max(self.MIN_PT, font.pointSizeF() - 0.5))
            shown = QFontMetrics(font).elidedText(value, Qt.ElideRight, space)
        self.setFont(font)
        self.setText(shown)


class LyricsView(QTextEdit):
    """Read-only lyrics: timed lines highlight and stay centred; untimed text scrolls with playback."""
    MUTED, CURRENT = '#62758A', '#007FAD'

    def __init__(self, parent):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet('QTextEdit { background:#ffffff; border:1px solid #657d85; border-radius:8px; color:#182D42; }')
        # Header row (LYRICS · source) above the scrolling text.
        self.setViewportMargins(0, 18, 0, 0)
        caption = 'background:transparent; border:0; font:bold 9px "' + UI_FONT + '"; letter-spacing:1px; color:'
        self.caption = QLabel('LYRICS', self)
        self.caption.setStyleSheet(caption + '#007FAD;')
        self.source = QLabel('', self)
        self.source.setStyleSheet(caption + '#62758A;')
        self.source.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lyrics = lyrics.NONE
        self.current = None
        self.touched = 0.0

    def wheelEvent(self, event):
        self.touched = time.monotonic()
        super().wheelEvent(event)

    def mousePressEvent(self, event):
        self.touched = time.monotonic()
        super().mousePressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.caption.setGeometry(12, 4, 80, 14)
        self.source.setGeometry(self.width() - 152, 4, 140, 14)

    def set_lyrics(self, value):
        self.lyrics = value or lyrics.NONE
        self.source.setText(f'{self.lyrics.source} · SYNCED' if self.lyrics and self.lyrics.timed
                            else (self.lyrics.source if self.lyrics else ''))
        self.current = None
        self.render(-1)
        self.verticalScrollBar().setValue(0)

    def render(self, highlight):
        if not self.lyrics:
            self.setHtml(f'<p align="center" style="color:{self.MUTED}; margin-top:24px">No lyrics for this song</p>'
                         f'<p align="center" style="color:{self.MUTED}; font-size:11px">Put Song.lrc beside Song.mp3, or embed lyrics in the file.</p>')
            return
        rows = []
        for i, (_, line) in enumerate(self.lyrics.lines):
            body = escape(line) or '&nbsp;'
            if i == highlight:
                rows.append(f'<p align="center" style="margin:3px 0; color:{self.CURRENT}; font-size:15px; font-weight:700">{body}</p>')
            else:
                color = self.MUTED if self.lyrics.timed else '#182D42'
                rows.append(f'<p align="center" style="margin:3px 0; color:{color}; font-size:13px">{body}</p>')
        self.setHtml(''.join(rows))

    def follow(self, seconds, duration):
        if not self.lyrics:
            return
        user_scrolling = time.monotonic() - self.touched < 3.5
        bar = self.verticalScrollBar()
        if self.lyrics.timed:
            index = self.lyrics.line_at(seconds)
            if index == self.current:
                return
            self.current = index
            keep = bar.value()
            self.render(index)
            bar.setValue(keep)
            if index >= 0 and not user_scrolling:
                block = self.document().findBlockByNumber(index)
                centre = self.document().documentLayout().blockBoundingRect(block).center().y()
                bar.setValue(int(centre - self.viewport().height() / 2))
        elif duration > 0 and not user_scrolling:
            bar.setValue(int(bar.maximum() * min(1.0, seconds / duration)))


class Player(QWidget):
    def __init__(self, database=None, auto_start=True):
        super().__init__()
        if database is None:
            data = data_directory()
            data.mkdir(parents=True, exist_ok=True)
            database = data / 'player.db'
        self.library = Library(database)
        self.current = None
        self.audio_stream = None
        self.classified_path = None
        self.successors = []
        self.duration = 0
        self.elapsed = 0
        self.started_at = 0
        self.playing = False
        self.paused = False
        self.audio_ready = False
        self.failed = set()
        self.back_stack = []
        self.mode = self.library.get('mode', 'SEQ')
        self.scope = self.library.get('scope', 'SINGER')
        self.volume = self.library.get('volume', 50)
        self.compact = False
        self.drag_offset = None
        self.buttons = {}
        self.setWindowTitle('QMediaPlayer')
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.make_ui()
        try:
            pygame.mixer.init()
            pygame.mixer.music.set_volume(self.volume / 100)
            self.audio_ready = True
        except pygame.error as exc:
            self.log('Audio unavailable', str(exc))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(150)
        self.layout_controls(False)
        self.update_mode()
        self.update_scope()
        self.update_classify_button()
        self.update_labels()
        if auto_start:
            QTimer.singleShot(0, self.startup)

    # Text buttons: (fill, ink). Labels are drawn by Qt at 10 px bold; widths come from measured text.
    TEXT_BUTTONS = {'delete': ('DEL', '#FCE8E9', '#AC3540'), 'restore': ('RESTORE', '#DDF3EF', '#0F8C7E'),
                    'restore_move': ('RESTORE MOVE', '#EEE6FC', '#6B36C9')}

    @staticmethod
    def text_style(fill, ink):
        return ('QPushButton {border:1px solid rgba(0,0,0,40); padding:0; border-radius:6px; background:%s; color:%s; '
                'font:bold 10px "%s";} QPushButton:pressed {border:2px solid #e64b42;} '
                'QPushButton:disabled {background:#a0a0a0;}' % (fill, ink, UI_FONT))

    def make_text_button(self, key, tooltip, label, fill, ink, callback):
        button = QPushButton(label, self)
        button.setAccessibleName(tooltip)
        button.setToolTip(tooltip)
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(self.text_style(fill, ink))
        button.clicked.connect(callback)
        self.buttons[key] = button
        return button

    def make_button(self, key, label, icon, callback, width=55, height=29):
        button = QPushButton(self)
        button.setAccessibleName(label)
        button.setToolTip(label)
        button.setFixedSize(width, height)
        path = ICONS / (icon + '.png')
        if path.exists():
            button.setIcon(QIcon(str(path)))
            button.setIconSize(QSize(width, height))
        else:
            button.setText(label)
        button.setStyleSheet('QPushButton {border:0; padding:0; background:transparent; border-radius:4px;} QPushButton:pressed {border:2px solid #e64b42;} QPushButton:disabled {background:#a0a0a0;}')
        button.clicked.connect(callback)
        self.buttons[key] = button
        return button

    def make_ui(self):
        for style in STYLES:
            self.make_button(style, style, style.upper(), lambda checked=False, s=style: self.classify(s),95)
        # Icon widths match the PNG artwork (tools/generate_icons.py), so nothing is stretched.
        specs = [
            ('vol_down','Volume -10%','VOL-',lambda: self.change_volume(-10),55),
            ('vol_up','Volume +10%','VOL+',lambda: self.change_volume(10),55),
            ('previous','Previous track','PlayPre',self.previous,78),
            ('play','Play / Pause','Play',self.toggle_play,60),
            ('next','Next track','PlayNext',self.next_track,79),
            ('eye','Genres shown · click to show lyrics','EYE',lambda: self.layout_controls(not self.compact),78),
            ('mode','Sequential · click for random','SEQ',lambda: self.set_mode('SEQ' if self.mode=='RANDOM' else 'RANDOM'),60),
            ('scope','Move all songs by this singer','SINGER',lambda: self.set_scope('ONE' if self.scope=='SINGER' else 'SINGER'),79),
            ('recent','Recent folders','RECENT',self.show_recent,29),
        ]
        for key,label,icon,callback,width in specs:
            self.make_button(key,label,icon,callback,width)
        self.make_button('exit','Exit','EXIT',self.close,30,30)
        self.make_text_button('delete','Delete current track',*self.TEXT_BUTTONS['delete'],self.delete_current)
        self.make_text_button('restore','Restore last deleted track',*self.TEXT_BUTTONS['restore'],self.restore)
        self.make_text_button('restore_move','Move the last classified song(s) back',*self.TEXT_BUTTONS['restore_move'],self.restore_move)
        classify = self.make_text_button('classify','Choose the classify folder','SET CLASSIFY','#B7791F','#FFFFFF',self.choose_classify)
        classify.setIcon(QIcon(str(ICONS / 'FOLDER.png')))
        classify.setIconSize(QSize(13, 13))
        self.clock_label = self.make_label()
        self.count_label = self.make_label()
        self.name_edit = FittedText(self)
        self.path_edit = FittedText(self, path=True, on_click=self.choose_folder)
        self.path_edit.setToolTip('Click to open a music folder')
        self.log_edit = FittedText(self)
        self.lyrics_view = LyricsView(self)

    def make_label(self):
        label = QLabel(self)
        label.setAlignment(Qt.AlignCenter)
        label.setStyleSheet('background:#ffe0a9; color:#903a18; border:1px solid #657d85; border-radius:4px; font:bold 12px "' + UI_FONT + '";')
        return label

    # (x, y, width) of each control; every row is 29 px high. See design/qmediaplayer-proposed.svg.
    FULL = {'name': (233, 31, 281), 'count': (519, 31, 58),
            'clock': (233, 67, 110), 'previous': (350, 67, 78), 'play': (433, 67, 60), 'next': (498, 67, 79),
            'vol_down': (233, 103, 55), 'vol_up': (288, 103, 55), 'eye': (350, 103, 78), 'mode': (433, 103, 60), 'scope': (498, 103, 79),
            'delete': (233, 138, 40), 'restore': (278, 138, 66), 'restore_move': (349, 138, 104), 'classify': (458, 138, 119),
            'path': (233, 172, 276), 'recent': (513, 172, 29), 'exit': (547, 171, 30),
            'log': (26, 208, 551)}
    COMPACT = {'name': (8, 8, 281), 'count': (294, 8, 58),
               'clock': (8, 44, 110), 'previous': (125, 44, 78), 'play': (208, 44, 60), 'next': (273, 44, 79),
               'vol_down': (8, 80, 55), 'vol_up': (63, 80, 55), 'eye': (125, 80, 78), 'mode': (208, 80, 60), 'scope': (273, 80, 79),
               'restore': (8, 116, 110), 'restore_move': (125, 116, 227),
               'log': (8, 293, 344)}
    FULL_SIZE, COMPACT_SIZE = (598, 262), (360, 330)
    LYRICS_RECT = (8, 152, 344, 136)

    def layout_controls(self, compact):
        """Full: genres + folder controls + status row. Compact (eye closed): playback rows, lyrics, status line."""
        self.compact = compact
        self.setFixedSize(*(self.COMPACT_SIZE if compact else self.FULL_SIZE))
        for i,style in enumerate(STYLES):
            self.buttons[style].move(26 + (i%2)*105,32+(i//2)*35)
            self.buttons[style].setVisible(not compact)
        widgets = dict(self.buttons, name=self.name_edit, count=self.count_label, clock=self.clock_label,
                       path=self.path_edit, log=self.log_edit)
        places = self.COMPACT if compact else self.FULL
        for key, widget in widgets.items():
            if key in STYLES:
                continue
            place = places.get(key)
            widget.setVisible(place is not None)
            if place:
                x, y, w = place
                widget.setGeometry(x, y, w, 30 if key == 'exit' else 29)
        self.lyrics_view.setGeometry(*self.LYRICS_RECT)
        self.lyrics_view.setVisible(compact)
        eye = self.buttons['eye']
        eye.setIcon(QIcon(str(ICONS / ('EYE_OFF.png' if compact else 'EYE.png'))))
        tip = 'Lyrics shown · click to show genres' if compact else 'Genres shown · click to show lyrics'
        eye.setToolTip(tip)
        eye.setAccessibleName(tip)
        for key in ('eye', 'mode', 'scope', 'recent'):
            self.buttons[key].setIconSize(self.buttons[key].size())
        if compact:
            self.lyrics_view.current = None
            self.update_lyrics()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor('#00b7ed'))
        painter.setPen(QPen(QColor('#657d85'),1))
        rect = QRectF(0.5,0.5,359,329) if self.compact else QRectF(15,22,572,226)
        painter.drawRoundedRect(rect,12,12)

    def mousePressEvent(self,event):
        if event.button() == Qt.LeftButton:
            self.drag_offset = event.globalPos() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self,event):
        if self.drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self.drag_offset)

    def mouseReleaseEvent(self,event):
        self.drag_offset = None

    def log(self, message, detail=None):
        self.log_edit.show_text(message)
        if detail:
            self.log_edit.setToolTip(message + '\n' + detail)
        self.setToolTip(message if not detail else message + '\n' + detail)

    def startup(self):
        root = self.library.get('root')
        if root and Path(root).is_dir():
            self.open_folder(root)
        else:
            self.choose_folder()

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self,'Select music folder',str(self.library.root or Path.home()))
        if folder:
            self.open_folder(folder)
        elif not self.library.root:
            self.log('Click the folder path to select music')

    def show_recent(self):
        """Dropdown of the five most recently opened folders."""
        menu = QMenu(self)
        current = str(self.library.root) if self.library.root else None
        folders = self.library.recent()
        for folder in folders:
            action = menu.addAction(('✓  ' if folder == current else '     ') + folder)
            action.setData(folder)
        if not folders:
            menu.addAction('No recent folders').setEnabled(False)
        menu.addSeparator()
        menu.addAction('Choose another folder…').setData('')
        button = self.buttons['recent']
        chosen = menu.exec_(button.mapToGlobal(QPoint(0, button.height())))
        if chosen is None or chosen.data() is None:
            return
        folder = chosen.data()
        if not folder:
            self.choose_folder()
        elif folder != current:
            if Path(folder).is_dir():
                self.open_folder(folder)
            else:
                self.log('Folder not found', folder)

    def choose_classify(self):
        """Pick the classify folder; it is stored, not displayed (hover CLASSIFY to see it)."""
        start = self.library.classify_dir or (self.library.root.parent if self.library.root else Path.home())
        folder = QFileDialog.getExistingDirectory(self,'Select classify folder',str(start))
        if not folder:
            return False
        try:
            self.library.set_classify(folder)
        except Exception as exc:
            self.log('Cannot use this classify folder',str(exc))
            return False
        self.update_classify_button()
        self.log('Classify folder set')
        self.update_labels()
        return True

    def update_classify_button(self):
        folder = self.library.classify_dir
        button = self.buttons['classify']
        button.setText(' CLASSIFY' if folder else ' SET CLASSIFY')
        button.setStyleSheet(self.text_style('#007FAD' if folder else '#B7791F', '#FFFFFF'))
        button.setToolTip(f'Classify folder: {folder}\nClick to choose another' if folder else 'Choose the classify folder')

    def update_lyrics(self):
        elapsed = self.elapsed + (time.monotonic()-self.started_at if self.playing else 0)
        self.lyrics_view.follow(elapsed, self.duration)

    def open_folder(self, folder):
        self.stop_audio()
        self.current = None
        self.failed.clear()
        self.back_stack = []
        try:
            saved = self.library.open(folder)
            self.path_edit.show_text(str(self.library.root))
            self.log(f'Loaded {len(self.library.tracks)} tracks')
            target = saved if saved in self.library.tracks else self.library.next(None,self.mode=='RANDOM')
            self.play_track(target)
        except Exception as exc:
            self.log('Open failed',str(exc))
        self.update_labels()

    def stop_audio(self):
        if self.audio_ready:
            pygame.mixer.music.stop()
            pygame.mixer.music.unload()
        if self.audio_stream is not None:
            self.audio_stream.close()
            self.audio_stream = None
        self.playing = False
        self.paused = False
        self.set_play_icon()

    def play_track(self, path, record_navigation=True):
        if record_navigation and self.current and self.current != path:
            self.back_stack.append(self.current)
        self.stop_audio()
        self.current = path
        self.classified_path = None
        self.successors = []
        self.elapsed = 0
        self.duration = 0
        if not path:
            self.name_edit.show_text('')
            self.lyrics_view.set_lyrics(lyrics.NONE)
            self.log('No tracks available')
            self.update_labels()
            return
        self.name_edit.show_text(Path(path).name)
        self.lyrics_view.set_lyrics(lyrics.load(path))
        if not self.audio_ready:
            self.log('Audio unavailable')
            self.update_labels()
            return
        try:
            # Decode from a private disk-backed snapshot, keeping the source
            # unlocked on Windows so classification never interrupts playback.
            self.audio_stream = tempfile.TemporaryFile(mode='w+b')
            with open(path, 'rb') as source:
                shutil.copyfileobj(source, self.audio_stream)
            self.audio_stream.seek(0)
            pygame.mixer.music.load(self.audio_stream, Path(path).suffix.lstrip('.'))
            pygame.mixer.music.set_volume(self.volume / 100)
            pygame.mixer.music.play()
            self.started_at = time.monotonic()
            self.playing = True
            self.library.played(path)
            try:
                meta = AudioMetadata(path)
                self.duration = float(meta.info.length) if meta else 0
            except Exception:
                pass
            self.failed.discard(path)
        except Exception as exc:
            self.stop_audio()
            self.failed.add(path)
            self.log('Cannot play; skipped',str(exc))
            if any(p not in self.failed for p in self.library.tracks):
                QTimer.singleShot(0,self.next_track)
            else:
                self.log('No playable tracks',str(exc))
        self.set_play_icon()
        self.update_labels()

    def next_track(self):
        if not self.library.root:
            self.log('Click the folder path to select music')
            return
        target = None
        if self.classified_path and self.mode == 'SEQ':
            target = next((p for p in self.successors if p in self.library.tracks), None)
        if target is None:
            target = self.library.next(self.current,self.mode=='RANDOM')
        for _ in range(len(self.library.tracks)):
            if target not in self.failed:
                break
            target = self.library.next(target,self.mode=='RANDOM')
        if target in self.failed:
            self.log('No playable tracks')
            return
        self.play_track(target)

    def previous(self):
        if not self.library.tracks:
            return
        if self.mode == 'RANDOM':
            target = None
            while self.back_stack:
                candidate = self.back_stack.pop()
                if candidate in self.library.tracks and candidate != self.current:
                    target = candidate
                    break
            if target is None:
                self.log('No previous track')
                return
        else:
            index = self.library.tracks.index(self.current) if self.current in self.library.tracks else 0
            target = self.library.tracks[(index-1)%len(self.library.tracks)]
        self.play_track(target, record_navigation=False)

    def toggle_play(self):
        if not self.audio_ready:
            self.log('Audio unavailable')
            return
        if self.paused:
            pygame.mixer.music.unpause()
            self.started_at = time.monotonic()
            self.paused = False
            self.playing = True
        elif self.playing:
            self.elapsed += time.monotonic() - self.started_at
            pygame.mixer.music.pause()
            self.paused = True
            self.playing = False
        elif self.current:
            self.failed.discard(self.current)
            self.play_track(self.current)
        else:
            self.next_track()
        self.set_play_icon()

    def set_play_icon(self):
        self.buttons['play'].setIcon(QIcon(str(ICONS / ('Pause.png' if self.playing else 'Play.png'))))

    def change_volume(self, amount):
        self.volume = min(100,max(0,self.volume + amount))
        if self.audio_ready:
            pygame.mixer.music.set_volume(self.volume/100)
        self.library.set('volume',self.volume)
        self.log(f'Volume {self.volume}%')

    def set_mode(self, mode):
        self.mode = mode
        self.library.set('mode',mode)
        self.update_mode()
        self.log('Sequential mode' if mode=='SEQ' else 'Random mode')

    def update_mode(self):
        button = self.buttons['mode']
        button.setIcon(QIcon(str(ICONS/(self.mode + '.png'))))
        tip = 'Random · click for sequential' if self.mode == 'RANDOM' else 'Sequential · click for random'
        button.setToolTip(tip)
        button.setAccessibleName(tip)

    def set_scope(self, scope):
        self.scope = 'ONE' if scope == 'ONE' else 'SINGER'
        self.library.set('scope', self.scope)
        self.update_scope()
        self.log('Move: this song only' if self.scope == 'ONE' else 'Move: all songs by this singer')

    def update_scope(self):
        button = self.buttons['scope']
        button.setIcon(QIcon(str(ICONS/(self.scope + '.png'))))
        tip = 'Move this song only · click for the whole singer' if self.scope == 'ONE' else 'Move all songs by this singer · click for this song only'
        button.setToolTip(tip)
        button.setAccessibleName(tip)

    def mutate_current(self):
        if not self.current or self.current not in self.library.tracks:
            self.log('Current track unavailable')
            return
        old = self.current
        index = self.library.tracks.index(old)
        was_paused = self.paused
        self.stop_audio()  # Release Windows file handle before moving the song.
        try:
            self.library.delete(old)
            message = 'Deleted'
            try:
                if not self.library.record_deletion(old):
                    message = 'Deleted (no classify folder: not listed)'
            except OSError as exc:
                message = 'Deleted (deletion list not updated)'
        except Exception as exc:
            if Path(old).exists():
                self.play_track(old)
                if was_paused:
                    self.toggle_play()
            else:
                self.library.scan()
                self.next_track()
            self.log('Operation failed',str(exc))
            return
        target = self.library.next(old,True) if self.mode=='RANDOM' else (self.library.tracks[index % len(self.library.tracks)] if self.library.tracks else None)
        self.play_track(target)
        self.log(message)

    def classify(self, style):
        if self.classified_path:
            self.log('Track already classified')
            return
        if not self.current or self.current not in self.library.tracks:
            self.log('Current track unavailable')
            return
        if self.library.classify_dir is None and not self.choose_classify():
            self.log('Choose the classify folder first')
            return
        index = self.library.tracks.index(self.current)
        successors = self.library.tracks[index+1:] + self.library.tracks[:index]
        try:
            destination, moved, errors = self.library.classify(self.current, style, self.scope)
        except Exception as exc:
            self.log('Move failed', str(exc))
            return
        self.classified_path = str(destination)
        self.successors = [p for p in successors if p in self.library.tracks]
        self.name_edit.setToolTip(str(destination))
        who = Path(self.current).name.split(' - ')[0].strip()
        message = f'Moved {moved} tracks by {who} to {style}' if moved > 1 else 'Moved: ' + style
        self.log(message + (f' ({errors} failed)' if errors else ''))
        self.update_labels()

    def restore_move(self):
        """Move the files of the latest genre click (one song or a whole singer) back."""
        if not self.library.root:
            self.log('Click the folder path to select music')
            return
        try:
            genre, restored, errors = self.library.restore_move()
        except Exception as exc:
            self.log('Move back failed', str(exc))
            return
        if genre is None:
            self.log('Nothing to move back')
            return
        for original, path in restored:
            self.failed.discard(path)
            if original == self.current:
                # Playback continues from the private stream; only the bookkeeping changes.
                self.current = path
                self.classified_path = None
                self.successors = []
                self.library.set('current:' + str(self.library.root), path)
                self.name_edit.setToolTip(path)
        count = len(restored)
        self.log(f'Moved back {count} track{"s" if count != 1 else ""} from {genre}' + (f' ({errors} failed)' if errors else ''))
        self.update_labels()

    def delete_current(self):
        self.mutate_current()

    def restore(self):
        if not self.library.root:
            self.log('Click the folder path to select music')
            return
        try:
            path = self.library.restore()
            self.log('Restored' if path else 'Nothing to restore')
            if path:
                self.failed.discard(str(path))
            self.update_labels()
        except Exception as exc:
            self.log('Restore failed',str(exc))

    @staticmethod
    def time_text(seconds):
        seconds = max(0,int(seconds))
        return f'{seconds//60:02d}:{seconds%60:02d}'

    def update_labels(self):
        elapsed = self.elapsed + (time.monotonic()-self.started_at if self.playing else 0)
        self.clock_label.setText(f'{self.time_text(elapsed)} / {self.time_text(self.duration)}')
        index = self.library.tracks.index(self.current)+1 if self.current in self.library.tracks else 0
        self.count_label.setText(f'{index}/{len(self.library.tracks)}')

    def tick(self):
        self.update_labels()
        if self.compact:
            self.update_lyrics()
        if self.audio_ready and self.playing and not pygame.mixer.music.get_busy():
            self.next_track()

    def closeEvent(self,event):
        self.timer.stop()
        self.stop_audio()
        self.library.close()
        if self.audio_ready:
            pygame.mixer.quit()
        event.accept()


def quit_on_signals(app, player):
    """Close normally on SIGTERM (the toolbox Stop button) or SIGINT.

    SDL takes these over when the mixer starts, so call this after Player().
    The signal is read through a socket: a Python handler alone never runs
    while a compiled build waits inside Qt's event loop.
    """
    reader, writer = socket.socketpair()
    reader.setblocking(False)
    writer.setblocking(False)
    signal.set_wakeup_fd(writer.fileno())
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: None)
    notifier = QSocketNotifier(reader.fileno(), QSocketNotifier.Read, app)

    def stop():
        notifier.setEnabled(False)
        player.close()
        app.quit()

    notifier.activated.connect(stop)
    return reader, writer  # must stay open while the application runs


def main():
    # Scale by the exact factor (e.g. 1.25 on a 125 % Windows display). Qt 5 otherwise rounds the widget
    # scale to 1 while fonts still grow, which pushes text out of the fixed 29 px boxes.
    if hasattr(QApplication, 'setHighDpiScaleFactorRoundingPolicy'):
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication(sys.argv)
    app.setFont(QFont(UI_FONT,9))
    player = Player()
    player.show()
    sockets = quit_on_signals(app, player)
    return app.exec_()


if __name__ == '__main__':
    sys.exit(main())
