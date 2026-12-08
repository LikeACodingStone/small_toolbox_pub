"""Windows/Linux music classifier. See run_player.bat and run_player.sh."""
import os
import sys
import time
import shutil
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
from PyQt5.QtCore import Qt, QTimer, QSize, QRectF, QPoint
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


class FittedText(QTextEdit):
    def __init__(self, parent, path=False, on_click=None):
        super().__init__(parent)
        self.path_mode = path
        self.on_click = on_click
        if on_click:
            self.viewport().setCursor(Qt.PointingHandCursor)
        self.full_text = ''
        self.setReadOnly(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setLineWrapMode(QTextEdit.NoWrap)
        self.document().setDocumentMargin(2)
        self.setStyleSheet('QTextEdit { background:#b0e0e6; border:1px solid #657d85; border-radius:4px; color:#303030; padding:1px; }')

    def mousePressEvent(self, event):
        if self.on_click and event.button() == Qt.LeftButton:
            self.on_click()
        else:
            super().mousePressEvent(event)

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
        font = QFont(UI_FONT, 9)
        space = max(1, self.viewport().width() - 8)
        if self.path_mode:
            shown = value
            while QFontMetrics(font).horizontalAdvance(shown) > space:
                parts = shown.replace('\\', '/').split('/')
                if len(parts) <= 1:
                    shown = QFontMetrics(font).elidedText(shown, Qt.ElideLeft, space)
                    break
                shown = '/'.join(parts[1:])
        else:
            for spacing in (100, 95, 90, 85, 80):
                font.setLetterSpacing(QFont.PercentageSpacing, spacing)
                if QFontMetrics(font).horizontalAdvance(value) <= space:
                    break
            while QFontMetrics(font).horizontalAdvance(value) > space and font.pointSizeF() > 7:
                font.setPointSizeF(font.pointSizeF() - 0.5)
            shown = QFontMetrics(font).elidedText(value, Qt.ElideRight, space)
        self.setFont(font)
        self.setPlainText(shown)


class LyricsView(QTextEdit):
    """Read-only lyrics: timed lines highlight and stay centred; untimed text scrolls with playback."""
    MUTED, CURRENT = '#62758A', '#007FAD'

    def __init__(self, parent):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet('QTextEdit { background:#ffffff; border:1px solid #657d85; border-radius:8px; color:#182D42; }')
        self.lyrics = lyrics.NONE
        self.current = None
        self.touched = 0.0

    def wheelEvent(self, event):
        self.touched = time.monotonic()
        super().wheelEvent(event)

    def mousePressEvent(self, event):
        self.touched = time.monotonic()
        super().mousePressEvent(event)

    def set_lyrics(self, value):
        self.lyrics = value or lyrics.NONE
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
        specs = [
            ('vol_down','Volume -10%','VOL-',lambda: self.change_volume(-10),55),
            ('vol_up','Volume +10%','VOL+',lambda: self.change_volume(10),55),
            ('previous','Previous track','PlayPre',self.previous,78),
            ('play','Play / Pause','Play',self.toggle_play,60),
            ('next','Next track','PlayNext',self.next_track,79),
            ('eye','Genres shown · click to show lyrics','EYE',lambda: self.layout_controls(not self.compact),55),
            ('mode','Sequential · click for random','SEQ',lambda: self.set_mode('SEQ' if self.mode=='RANDOM' else 'RANDOM'),55),
            ('scope','Move all songs by this singer','SINGER',lambda: self.set_scope('ONE' if self.scope=='SINGER' else 'SINGER'),78),
            ('restore','Restore last deleted track','RESTORE',self.restore,60),
            ('restore_move','Move the last classified song(s) back','RESTORE_MOVE',self.restore_move,79),
            ('delete','Delete current track','DEL',self.delete_current,110),
            ('classify','Choose the classify folder','CLASSIFY',self.choose_classify,55),
            ('recent','Recent folders','RECENT',self.show_recent,26),
        ]
        for key,label,icon,callback,width in specs:
            self.make_button(key,label,icon,callback,width)
        self.make_button('exit','Exit','EXIT',self.close,30,30)
        self.time_label = self.make_label()
        self.total_label = self.make_label()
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

    def layout_controls(self, compact):
        """Full: genres + folder controls. Compact (eye closed): playback rows + scrolling lyrics."""
        self.compact = compact
        self.setFixedSize(360 if compact else 598, 262 if compact else 228)
        dx, dy = (-227,-23) if compact else (0,0)
        for i,style in enumerate(STYLES):
            self.buttons[style].move(26 + (i%2)*105,32+(i//2)*35)
            self.buttons[style].setVisible(not compact)
        for key,x,y in [('vol_down',233,67),('vol_up',288,67),('previous',350,67),('play',433,67),('next',498,67),
                        ('eye',233,103),('mode',288,103),('scope',350,103),('restore',433,103),('restore_move',498,103)]:
            self.buttons[key].move(x+dx,y+dy)
        for key,x,y in [('delete',233,138),('classify',233,172),('recent',521,172),('exit',548,171)]:
            self.buttons[key].move(x,y)
            self.buttons[key].setVisible(not compact)
        for widget,x,y,w in [(self.time_label,233,31,55),(self.total_label,288,31,55),(self.count_label,519,31,58),(self.name_edit,350,31,164)]:
            widget.setGeometry(x+dx,y+dy,w,29)
        self.path_edit.setGeometry(288,172,231,29)
        self.log_edit.setGeometry(350,138,227,29)
        self.path_edit.setVisible(not compact)
        self.log_edit.setVisible(not compact)
        self.lyrics_view.setGeometry(8,116,344,138)
        self.lyrics_view.setVisible(compact)
        eye = self.buttons['eye']
        eye.setIcon(QIcon(str(ICONS / ('EYE_OFF.png' if compact else 'EYE.png'))))
        tip = 'Lyrics shown · click to show genres' if compact else 'Genres shown · click to show lyrics'
        eye.setToolTip(tip)
        eye.setAccessibleName(tip)
        if compact:
            self.lyrics_view.current = None
            self.update_lyrics()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor('#00b7ed'))
        painter.setPen(QPen(QColor('#657d85'),1))
        rect = QRectF(0.5,0.5,359,261) if self.compact else QRectF(15,22,572,192)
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
        button.setIcon(QIcon(str(ICONS / ('CLASSIFY.png' if folder else 'CLASSIFY_SET.png'))))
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
        self.time_label.setText(self.time_text(elapsed))
        self.total_label.setText(self.time_text(self.duration))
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


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication(sys.argv)
    app.setFont(QFont(UI_FONT,9))
    player = Player()
    player.show()
    return app.exec_()


if __name__ == '__main__':
    sys.exit(main())
