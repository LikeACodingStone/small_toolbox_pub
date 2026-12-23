"""Offscreen integration tests using real WAV files and SDL's dummy audio."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
os.environ.setdefault('SDL_AUDIODRIVER','dummy')
import signal
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from PyQt5.QtWidgets import QApplication
from player import Player

app = QApplication.instance() or QApplication([])


class PlayerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base/'music'
        self.root.mkdir()
        for n in range(3):
            with wave.open(str(self.root/f'{n}.wav'),'wb') as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(8000)
                f.writeframes(b'\0\0'*80000)
        self.player = Player(self.base/'player.db',auto_start=False)
        self.player.show()
        self.player.open_folder(str(self.root))
        self.player.library.set_classify(self.base/'classify')
        self.player.update_classify_button()
        app.processEvents()

    def tearDown(self):
        self.player.close()
        app.processEvents()
        self.temp.cleanup()

    def test_play_pause_delete_restore_and_classification(self):
        p = self.player
        self.assertTrue(p.playing)
        self.assertEqual(p.count_label.text(),'1/3')
        p.toggle_play()
        self.assertTrue(p.paused)
        p.toggle_play()
        p.delete_current()
        current = p.current
        self.assertTrue(current.endswith('1.wav'))
        self.assertTrue(p.playing)
        self.assertFalse((self.root/'0.wav').exists())
        listed = next((self.base/'classify'/'cache').glob('*.txt')).read_text(encoding='utf-8')
        self.assertTrue(listed.rstrip().endswith('\t0.wav'))
        p.restore()
        self.assertTrue((self.root/'0.wav').exists())
        self.assertEqual(p.current,current)
        started = p.started_at
        stream = p.audio_stream
        p.classify('metal')
        self.assertEqual(p.current, current)
        self.assertEqual(p.started_at, started)
        self.assertIs(p.audio_stream, stream)
        self.assertTrue(p.playing)
        self.assertFalse(Path(current).exists())
        import pygame
        self.assertTrue(pygame.mixer.music.get_busy())
        self.assertTrue((self.base/'classify'/'metal'/'1.wav').exists())
        pygame.mixer.music.stop()
        p.tick()
        self.assertTrue(p.current.endswith('2.wav'))
        p.delete_current()
        self.assertTrue(p.current.endswith('0.wav'))
        p.restore()
        self.assertTrue((self.root/'2.wav').exists())
        self.assertTrue(p.current.endswith('0.wav'))

    def test_classify_paused_and_last_track(self):
        p = self.player
        p.toggle_play()
        p.classify('metal')
        self.assertTrue(p.paused)
        self.assertFalse(p.playing)
        p.classify('blues')
        self.assertEqual(p.log_edit.toPlainText(), 'Track already classified')
        self.assertFalse((self.base/'classify'/'blues').exists())
        p.toggle_play()
        self.assertTrue(p.playing)
        p.next_track()
        self.assertTrue(p.current.endswith('1.wav'))
        p.classify('metal')
        p.next_track()
        p.classify('metal')
        self.assertEqual(p.library.tracks, [])
        self.assertTrue(p.playing)
        import pygame
        pygame.mixer.music.stop()
        p.tick()
        self.assertIsNone(p.current)
        self.assertFalse(p.playing)
        self.assertIsNone(p.audio_stream)

    def test_random_previous_tracks_actual_history(self):
        p = self.player
        p.set_mode('RANDOM')
        first = p.current
        p.next_track()
        second = p.current
        p.next_track()
        third = p.current
        self.assertEqual(len({first,second,third}),3)
        p.previous()
        self.assertEqual(p.current,second)
        p.previous()
        self.assertEqual(p.current,first)

    def test_restore_move_keeps_playing_and_allows_reclassify(self):
        p = self.player
        current = p.current
        stream = p.audio_stream
        p.classify('metal')
        self.assertFalse(Path(current).exists())
        p.restore_move()
        self.assertTrue(Path(current).exists())
        self.assertEqual(p.current, current)
        self.assertIsNone(p.classified_path)
        self.assertIs(p.audio_stream, stream)
        self.assertTrue(p.playing)
        self.assertEqual(p.log_edit.toPlainText(), 'Moved back 1 track from metal')
        p.classify('blues')
        self.assertTrue((self.base/'classify'/'blues'/Path(current).name).exists())
        p.restore_move()
        p.restore_move()
        self.assertEqual(p.log_edit.toPlainText(), 'Nothing to move back')

    def test_singer_scope_toggle(self):
        p = self.player
        for name in ('Abba - One.wav', 'Abba - Two.wav'):
            (self.root/name).write_bytes((self.root/'0.wav').read_bytes())
        p.open_folder(str(self.root))
        p.play_track(str(self.root/'Abba - One.wav'))
        p.set_scope('ONE')
        p.buttons['scope'].click()
        self.assertEqual(p.scope, 'SINGER')
        p.classify('solo')
        self.assertEqual(p.log_edit.toPlainText(), 'Moved 2 tracks by Abba to solo')
        self.assertEqual(len(p.library.tracks), 3)

    def test_lyrics_panel_follows_playback(self):
        p = self.player
        song = Path(p.current)
        song.with_suffix('.lrc').write_text('[00:00.00]First\n[00:00.50]Second\n[00:30.00]Later', encoding='utf-8')
        p.play_track(str(song))
        p.buttons['eye'].click()
        self.assertTrue(p.compact)
        self.assertTrue(p.lyrics_view.isVisible())
        self.assertFalse(p.buttons['other'].isVisible())
        p.elapsed, p.started_at = 1.0, __import__('time').monotonic()
        p.tick()
        self.assertEqual(p.lyrics_view.current, 1)
        self.assertIn('Second', p.lyrics_view.toPlainText())
        p.buttons['eye'].click()
        self.assertFalse(p.compact)
        self.assertFalse(p.lyrics_view.isVisible())

    def test_layout_icons_and_end_of_track(self):
        p = self.player
        for key, button in p.buttons.items():
            # Artwork buttons carry an icon; DEL / RESTORE / RESTORE MOVE / CLASSIFY are Qt-drawn text.
            self.assertTrue(not button.icon().isNull() or button.text().strip(), key)
        self.assertIn('CLASSIFY', p.buttons['classify'].text())
        p.layout_controls(True)
        self.assertEqual(p.width(),360)
        self.assertFalse(p.buttons['delete'].isVisible())
        self.assertTrue(p.buttons['restore'].isVisible())
        for key in ['eye','mode','scope','restore','restore_move']:
            self.assertTrue(p.rect().contains(p.buttons[key].geometry()))
        self.assertTrue(p.rect().contains(p.lyrics_view.geometry()))
        self.assertTrue(p.log_edit.isVisible())   # compact mode keeps a status line
        self.assertTrue(p.rect().contains(p.log_edit.geometry()))
        p.layout_controls(False)
        self.assertTrue(p.log_edit.isVisible())
        for key,button in p.buttons.items():
            if button.isVisible():
                self.assertTrue(p.rect().contains(button.geometry()), key)
        p.buttons['mode'].click()
        self.assertEqual(p.mode,'RANDOM')
        p.buttons['mode'].click()
        self.assertEqual(p.mode,'SEQ')
        import pygame
        pygame.mixer.music.stop()
        p.tick()
        self.assertTrue(p.current.endswith('1.wav'))
        p.change_volume(1000)
        self.assertEqual(p.volume,100)
        p.change_volume(-1000)
        self.assertEqual(p.volume,0)


    def test_layouts_do_not_cover_text(self):
        """No two visible controls overlap, and every Qt-drawn label fits inside its button."""
        from PyQt5.QtGui import QFontMetrics
        p = self.player
        p.log('Moved 3 tracks by The Northbound to metal')
        p.name_edit.show_text('The Northbound - Midnight Drive on the Long Empty Highway (Live).mp3')
        for compact in (False, True):
            p.layout_controls(compact)
            widgets = [w for w in list(p.buttons.values()) + [p.name_edit, p.path_edit, p.log_edit, p.clock_label,
                       p.count_label, p.lyrics_view] if not w.isHidden()]
            for i, a in enumerate(widgets):
                self.assertTrue(p.rect().contains(a.geometry()), a.accessibleName() or type(a).__name__)
                for b in widgets[i + 1:]:
                    self.assertFalse(a.geometry().intersects(b.geometry()),
                                     (compact, a.accessibleName() or type(a).__name__, b.accessibleName() or type(b).__name__))
            for key in ('restore', 'restore_move', 'delete', 'classify'):
                button = p.buttons[key]
                if button.isHidden():
                    continue
                need = QFontMetrics(button.font()).horizontalAdvance(button.text())
                if not button.icon().isNull():
                    need += button.iconSize().width() + 4
                self.assertLessEqual(need + 8, button.width(), key)
            # Long names shrink but never below 95 % spacing / 8 pt; the rest is elided.
            font = p.name_edit.font()
            self.assertGreaterEqual(font.pointSizeF(), 8.0)
            self.assertGreaterEqual(font.letterSpacing(), 95.0)
            self.assertTrue(p.name_edit.text().endswith('…'))
            self.assertEqual(p.name_edit.toPlainText(), 'The Northbound - Midnight Drive on the Long Empty Highway (Live).mp3')

# Runs main() and reports when the event loop is up.
STOPPABLE = '''
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication
import player
run = QApplication.exec_
def ready():
    QTimer.singleShot(0, lambda: print('ready', flush=True))
    return run()
QApplication.exec_ = lambda *_: ready()
raise SystemExit(player.main())
'''


@unittest.skipIf(os.name == 'nt', 'Windows does not deliver these signals')
class StopSignalTests(unittest.TestCase):
    def test_terminate_and_interrupt_close_the_player(self):
        for number in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(signal=number), tempfile.TemporaryDirectory() as folder:
                process = subprocess.Popen(
                    [sys.executable, '-c', STOPPABLE], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, cwd=Path(__file__).resolve().parents[1],
                    env={**os.environ, 'HOME': folder, 'XDG_DATA_HOME': folder})
                try:
                    for line in process.stdout:
                        if line.strip() == 'ready':
                            break
                    process.send_signal(number)
                    self.assertEqual(process.wait(timeout=10), 0)
                finally:
                    process.kill()
                    process.communicate()

if __name__=='__main__':
    unittest.main()
