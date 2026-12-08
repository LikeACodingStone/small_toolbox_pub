import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from library import Library, singer
import lyrics


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base / 'source'
        self.root.mkdir()
        self.db = self.base / 'test.db'
        self.lib = Library(self.db)

    def tearDown(self):
        self.lib.close()
        self.temp.cleanup()

    def songs(self, count):
        for n in range(count):
            (self.root / f'{n:02d}.mp3').write_bytes(f'audio-{n}'.encode())
        self.lib.open(self.root)
        return self.lib.tracks.copy()

    def test_opus_scan_case_insensitive_and_trash_excluded(self):
        album = self.root / 'album'
        album.mkdir()
        expected = [self.root / 'track.opus', album / 'TRACK.OPUS']
        for path in expected:
            path.write_bytes(b'scan-only fixture')
        trash = self.root / 'tmp_trash'
        trash.mkdir()
        (trash / 'deleted.opus').write_bytes(b'excluded')
        self.lib.open(self.root)
        self.assertEqual(set(self.lib.tracks), {str(p) for p in expected})

    def test_classify_collision_and_history(self):
        song = self.songs(1)[0]
        self.lib.played(song)
        self.lib.set_classify(self.base / 'classify')
        target = self.base / 'classify' / 'metal'
        target.mkdir(parents=True)
        (target/'00.mp3').write_bytes(b'existing')
        moved, count, errors = self.lib.classify(song,'metal')
        self.assertEqual((count, errors), (1, 0))
        self.assertEqual(moved.name,'00 (1).mp3')
        self.assertEqual(moved.read_bytes(),b'audio-0')
        self.assertEqual((target/'00.mp3').read_bytes(),b'existing')
        self.assertFalse(Path(song).exists())
        self.assertEqual(self.lib.history[-1]['status'],'classified')
        self.assertEqual(self.lib.tracks,[])

    def test_trash_limit_lifo_restart_and_scan_exclusion(self):
        songs = self.songs(12)
        for path in songs:
            self.lib.delete(path)
        self.assertEqual(len(list((self.root/'tmp_trash').iterdir())),10)
        self.lib.scan()
        self.assertEqual(self.lib.tracks,[])
        self.lib.close()
        self.lib = Library(self.db)
        self.lib.open(self.root)
        restored = [str(self.lib.restore()) for _ in range(10)]
        self.assertEqual(restored,list(reversed(songs[2:])))
        self.assertIsNone(self.lib.restore())
        self.assertFalse(Path(songs[0]).exists())
        self.assertEqual(Path(songs[-1]).read_bytes(),b'audio-11')

    def test_restore_nested_original_collision_and_root_isolation(self):
        nested = self.root/'album'
        nested.mkdir()
        song = nested/'song.mp3'
        song.write_bytes(b'original')
        self.lib.open(self.root)
        self.lib.delete(str(song))
        song.write_bytes(b'new')
        other = self.base/'other'
        other.mkdir()
        self.lib.open(other)
        self.assertIsNone(self.lib.restore())
        self.lib.open(self.root)
        restored = self.lib.restore()
        self.assertEqual(restored,nested/'song (1).mp3')
        self.assertEqual(restored.read_bytes(),b'original')
        self.assertEqual(song.read_bytes(),b'new')

    def test_random_round_restart_and_boundary(self):
        songs = self.songs(8)
        first = self.lib.next(None,True)
        self.lib.played(first)
        self.lib.close()
        self.lib = Library(self.db)
        self.assertEqual(self.lib.open(self.root),first)
        current = first
        self.lib.played(current)
        seen = [first]
        for _ in range(7):
            current = self.lib.next(current,True)
            seen.append(current)
            self.lib.played(current)
        self.assertEqual(set(seen),set(songs))
        self.assertEqual(len(set(seen)),8)
        following = self.lib.next(current,True)
        self.assertNotEqual(following,current)

    def test_single_track_round_and_missing_source(self):
        song = self.songs(1)[0]
        for _ in range(3):
            self.assertEqual(self.lib.next(song,True),song)
            self.lib.played(song)
        Path(song).unlink()
        with self.assertRaises(FileNotFoundError):
            self.lib.delete(song)
        self.assertEqual(self.lib.db.execute('SELECT count(*) FROM trash').fetchone()[0],0)

    def named(self, *names):
        for name in names:
            (self.root / name).write_bytes(name.encode())
        self.lib.open(self.root)
        self.lib.set_classify(self.base / 'sorted')
        return [str(self.root / n) for n in names]

    def test_classify_requires_chosen_folder(self):
        song = self.songs(1)[0]
        with self.assertRaises(FileNotFoundError):
            self.lib.classify(song, 'metal')
        self.assertTrue(Path(song).exists())

    def test_scope_singer_moves_same_singer_only(self):
        a1, a2, b1, plain = self.named('Abba - One.mp3', 'ABBA - Two.mp3', 'Beck - Loser.mp3', 'Untitled.mp3')
        self.assertEqual(singer(a1), singer(a2))
        dest, moved, errors = self.lib.classify(a1, 'solo', 'SINGER')
        self.assertEqual((moved, errors), (2, 0))
        self.assertEqual(sorted(p.name for p in (self.base / 'sorted' / 'solo').iterdir()), ['ABBA - Two.mp3', 'Abba - One.mp3'])
        self.assertEqual(sorted(self.lib.tracks), sorted([b1, plain]))
        _, moved, _ = self.lib.classify(plain, 'other', 'SINGER')
        self.assertEqual(moved, 1)

    def test_scope_one_moves_single_song(self):
        a1, a2 = self.named('Abba - One.mp3', 'Abba - Two.mp3')
        _, moved, _ = self.lib.classify(a1, 'solo', 'ONE')
        self.assertEqual(moved, 1)
        self.assertTrue(Path(a2).exists())

    def test_restore_move_undoes_latest_batch_lifo_and_survives_restart(self):
        a1, a2, b1 = self.named('Abba - One.mp3', 'Abba - Two.mp3', 'Beck - Loser.mp3')
        self.lib.classify(a1, 'solo', 'SINGER')
        self.lib.classify(b1, 'metal', 'ONE')
        self.assertEqual(self.lib.move_batches(), 2)
        self.lib.close()
        self.lib = Library(self.db)
        self.lib.open(self.root)
        genre, restored, errors = self.lib.restore_move()
        self.assertEqual((genre, restored, errors), ('metal', [(b1, b1)], 0))
        genre, restored, _ = self.lib.restore_move()
        self.assertEqual(genre, 'solo')
        self.assertEqual(sorted(r for _, r in restored), sorted([a1, a2]))
        self.assertEqual(Path(a1).read_bytes(), b'Abba - One.mp3')
        self.assertEqual(sorted(self.lib.tracks), sorted([a1, a2, b1]))
        self.assertEqual(self.lib.restore_move(), (None, [], 0))

    def test_restore_move_collision_keeps_both(self):
        (a1,) = self.named('Abba - One.mp3')
        self.lib.classify(a1, 'solo')
        Path(a1).write_bytes(b'newer')
        _, restored, _ = self.lib.restore_move()
        self.assertEqual(Path(restored[0][1]).name, 'Abba - One (1).mp3')
        self.assertEqual(Path(a1).read_bytes(), b'newer')

    def test_deletion_list_monthly_file(self):
        songs = self.songs(2)
        self.assertFalse(self.lib.record_deletion(songs[0]))  # no classify folder yet
        self.lib.set_classify(self.base / 'sorted')
        for song in songs:
            self.lib.delete(song)
            self.assertTrue(self.lib.record_deletion(song))
        log = self.base / 'sorted' / 'cache' / datetime.now().strftime('%Y-%m.txt')
        lines = log.read_text(encoding='utf-8').splitlines()
        self.assertEqual([line.split('\t')[1] for line in lines], ['00.mp3', '01.mp3'])

    def test_recent_folders_keep_five_newest(self):
        folders = []
        for n in range(7):
            folder = self.base / f'music{n}'
            folder.mkdir()
            self.lib.open(folder)
            folders.append(str(folder.resolve()))
        self.lib.open(self.base / 'music3')
        self.assertEqual(self.lib.recent(), [folders[3], folders[6], folders[5], folders[4], folders[2]])

    def test_classify_folder_inside_music_is_excluded(self):
        (self.root / 'a.mp3').write_bytes(b'a')
        inside = self.root / 'sorted'
        inside.mkdir()
        (inside / 'b.mp3').write_bytes(b'b')
        self.lib.open(self.root)
        self.assertEqual(len(self.lib.tracks), 2)
        self.lib.set_classify(inside)
        self.assertEqual(self.lib.tracks, [str(self.root / 'a.mp3')])
        with self.assertRaises(ValueError):
            self.lib.set_classify(self.root)


class LyricsTests(unittest.TestCase):
    def test_lrc_parse(self):
        l = lyrics.parse('[ar:x]\n[offset:500]\n[00:01.50][00:10.00]Hello\n[00:05.2]World\n[01:02.345]Bye')
        self.assertTrue(l.timed)
        self.assertEqual([t for t, _ in l.lines], [1.0, 4.7, 9.5, 61.845])
        self.assertEqual((l.line_at(0), l.line_at(5), l.line_at(999)), (-1, 1, 3))
        plain = lyrics.parse('\n\nOne\n\nTwo\n')
        self.assertFalse(plain.timed)
        self.assertEqual([t for _, t in plain.lines], ['One', '', 'Two'])
        self.assertFalse(lyrics.parse(''))

    def test_sidecar_gbk_and_embedded_id3(self):
        with tempfile.TemporaryDirectory() as temp:
            song = Path(temp) / 'Abba - One.mp3'
            song.write_bytes(b'')
            self.assertFalse(lyrics.load(song))
            from mutagen.id3 import ID3, USLT
            tags = ID3()
            tags.add(USLT(encoding=3, lang='eng', desc='', text='[00:02.00]Embedded line'))
            tags.save(str(song))
            got = lyrics.load(song)
            self.assertEqual((got.source, got.lines), ('EMBEDDED', [(2.0, 'Embedded line')]))
            song.with_suffix('.lrc').write_bytes('[00:01.00]月亮代表我的心'.encode('gbk'))
            got = lyrics.load(song)
            self.assertEqual((got.source, got.lines), ('LRC', [(1.0, '月亮代表我的心')]))


if __name__=='__main__':
    unittest.main()
