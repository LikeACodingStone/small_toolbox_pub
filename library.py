"""Persistent music library and reversible file operations (no GUI dependency)."""
import json
import random
import shutil
import sqlite3
import time
import uuid
from datetime import datetime
from pathlib import Path

STYLES = ('other', 'rockPOP', 'blues', 'country', 'chinese', 'punk', 'hardrock', 'jPop', 'solo', 'metal')
EXTENSIONS = {'.mp3', '.flac', '.wav', '.ogg', '.opus', '.m4a', '.aac', '.wma'}
RECENT = 5          # remembered source folders
MOVE_BATCHES = 20   # undoable genre moves per source folder


def singer(path):
    """Singer = file name text before ' - ' (case-insensitive); '' when there is none."""
    name = Path(path).name
    i = name.find(' - ')
    return name[:i].strip().casefold() if i > 0 else ''


def unique_path(path):
    path = Path(path)
    candidate = path
    n = 1
    while candidate.exists():
        candidate = path.with_name(f'{path.stem} ({n}){path.suffix}')
        n += 1
    return candidate


class Library:
    def __init__(self, database):
        self.db = sqlite3.connect(str(database))
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS trash (
                id INTEGER PRIMARY KEY AUTOINCREMENT, root TEXT NOT NULL,
                original TEXT NOT NULL, stored TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS moves (
                id INTEGER PRIMARY KEY AUTOINCREMENT, root TEXT NOT NULL, batch INTEGER NOT NULL,
                genre TEXT NOT NULL, original TEXT NOT NULL, stored TEXT NOT NULL);
        ''')
        self.root = None
        self.tracks = []
        self.queue = []
        self.history = []
        self.random = random.Random(time.time_ns())

    def get(self, key, default=None):
        row = self.db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key, value):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (key, json.dumps(value)))

    def open(self, folder):
        root = Path(folder).resolve()
        if not root.is_dir():
            raise FileNotFoundError('Source folder not found')
        self.root = root
        self.scan()
        self.history = []
        saved_queue = self.get('queue:' + str(root))
        self.queue = [p for p in saved_queue if p in self.tracks] if saved_queue is not None else self.tracks.copy()
        if saved_queue is None:
            self.random.shuffle(self.queue)
        self.set('root', str(root))
        self.remember(root)
        return self.get('current:' + str(root))

    # ---- folders -----------------------------------------------------------------------
    def recent(self):
        """Up to five recently opened source folders, newest first."""
        return list(self.get('recent', []))

    def remember(self, root):
        folders = [str(root)] + [f for f in self.recent() if f != str(root)]
        self.set('recent', folders[:RECENT])

    @property
    def classify_dir(self):
        """The folder that receives genre subfolders and cache/; None until chosen."""
        value = self.get('classify')
        return Path(value) if value else None

    def set_classify(self, folder):
        folder = Path(folder).resolve()
        if self.root and folder == self.root:
            raise ValueError('Classify folder must differ from the music folder')
        folder.mkdir(parents=True, exist_ok=True)
        self.set('classify', str(folder))
        if self.root and self.root in folder.parents:
            self.scan()  # a classify folder inside the music folder leaves the scan
        return folder

    def scan(self):
        import os
        tracks = []
        excluded = self.classify_dir
        for folder, dirs, files in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if d.lower() not in {'tmp_trash', 'classify'} and not Path(folder, d).is_symlink()
                             and (excluded is None or Path(folder, d).resolve() != excluded))
            tracks.extend(str(Path(folder, f)) for f in files if Path(f).suffix.lower() in EXTENSIONS and not f.startswith('.') and not Path(folder, f).is_symlink())
        self.tracks = sorted(tracks, key=str.casefold)

    def remember_queue(self):
        if self.root:
            self.set('queue:' + str(self.root), self.queue)

    def played(self, path):
        if not self.history or self.history[-1]['path'] != path or self.history[-1]['status'] != 'available':
            self.history.append({'path': path, 'status': 'available'})
        self.queue = [p for p in self.queue if p != path]
        self.remember_queue()
        self.set('current:' + str(self.root), path)

    def next(self, current, random_mode=False):
        if not self.tracks:
            return None
        if random_mode:
            self.queue = [p for p in self.queue if p in self.tracks]
            if not self.queue:
                self.queue = self.tracks.copy()
                self.random.shuffle(self.queue)
                if len(self.queue) > 1 and self.queue[0] == current:
                    self.queue[0], self.queue[1] = self.queue[1], self.queue[0]
            result = self.queue.pop(0)
            self.remember_queue()
            return result
        if current in self.tracks:
            return self.tracks[(self.tracks.index(current) + 1) % len(self.tracks)]
        return self.tracks[0]

    def forget(self, path, status):
        self.tracks = [p for p in self.tracks if p != path]
        self.queue = [p for p in self.queue if p != path]
        for item in self.history:
            if item['path'] == path:
                item['status'] = status
        self.remember_queue()

    def classify(self, path, style, scope='SINGER'):
        """Move path to <classify>/<style>; scope SINGER also moves the same singer's other tracks.

        Returns (destination of path, number of tracks moved, number of failures). All files of
        one call form one batch that restore_move() returns together.
        """
        if style not in STYLES:
            raise ValueError('Unknown category')
        if self.classify_dir is None:
            raise FileNotFoundError('Choose the classify folder first')
        target = self.classify_dir / style
        target.mkdir(parents=True, exist_ok=True)
        batch = time.time_ns()
        others = []
        if scope == 'SINGER' and singer(path):
            others = [p for p in self.tracks if p != path and singer(p) == singer(path)]
        dest = self._move_recorded(path, target, batch, style)
        moved, errors = 1, 0
        for other in others:
            try:
                self._move_recorded(other, target, batch, style)
                moved += 1
            except OSError:
                errors += 1
        with self.db:
            self.db.execute('DELETE FROM moves WHERE root=? AND batch NOT IN (SELECT DISTINCT batch FROM moves WHERE root=? ORDER BY batch DESC LIMIT ?)',
                            (str(self.root), str(self.root), MOVE_BATCHES))
        return dest, moved, errors

    def _move_recorded(self, path, target, batch, style):
        dest = unique_path(target / Path(path).name)
        shutil.move(path, dest)
        self.forget(path, 'classified')
        with self.db:
            self.db.execute('INSERT INTO moves(root,batch,genre,original,stored) VALUES (?,?,?,?,?)',
                            (str(self.root), batch, style, path, str(dest)))
        return dest

    def move_batches(self):
        row = self.db.execute('SELECT count(DISTINCT batch) FROM moves WHERE root=?', (str(self.root),)).fetchone()
        return row[0] if row else 0

    def restore_move(self):
        """Move the files of the latest genre move back. Returns (genre, [(original, restored)], failures)."""
        rows = self.db.execute('SELECT id,genre,original,stored FROM moves WHERE root=? AND batch=(SELECT max(batch) FROM moves WHERE root=?) ORDER BY id',
                               (str(self.root), str(self.root))).fetchall()
        if not rows:
            return None, [], 0
        restored, errors = [], 0
        for ident, genre, original, stored in rows:
            try:
                if not Path(stored).exists():
                    raise FileNotFoundError(stored)
                target = unique_path(original)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(stored, target)
                with self.db:
                    self.db.execute('DELETE FROM moves WHERE id=?', (ident,))
                restored.append((original, str(target)))
            except OSError:
                errors += 1
        self.scan()
        for _, path in restored:
            if path in self.tracks and path not in self.queue:
                self.queue.append(path)
        self.remember_queue()
        return rows[0][1], restored, errors

    def record_deletion(self, path):
        """Append the deleted file name to <classify>/cache/YYYY-MM.txt; False without a classify folder."""
        if self.classify_dir is None:
            return False
        cache = self.classify_dir / 'cache'
        cache.mkdir(parents=True, exist_ok=True)
        now = datetime.now()
        with open(cache / now.strftime('%Y-%m.txt'), 'a', encoding='utf-8') as log:
            log.write(now.strftime('%Y-%m-%d %H:%M') + '\t' + Path(path).name + '\n')
        return True

    def delete(self, path):
        if path not in self.tracks:
            raise FileNotFoundError('Track unavailable')
        trash = self.root / 'tmp_trash'
        trash.mkdir(exist_ok=True)
        stored = trash / (uuid.uuid4().hex + Path(path).suffix)
        shutil.move(path, stored)
        try:
            with self.db:
                self.db.execute('INSERT INTO trash(root,original,stored) VALUES (?,?,?)', (str(self.root), path, str(stored)))
        except Exception:
            shutil.move(stored, path)
            raise
        self.forget(path, 'deleted')
        rows = self.db.execute('SELECT id,stored FROM trash WHERE root=? ORDER BY id DESC LIMIT -1 OFFSET 10', (str(self.root),)).fetchall()
        for ident, old in rows:
            Path(old).unlink(missing_ok=True)
            with self.db:
                self.db.execute('DELETE FROM trash WHERE id=?', (ident,))

    def restore(self):
        row = self.db.execute('SELECT id,original,stored FROM trash WHERE root=? ORDER BY id DESC LIMIT 1', (str(self.root),)).fetchone()
        if not row:
            return None
        ident, original, stored = row
        if not Path(stored).exists():
            with self.db:
                self.db.execute('DELETE FROM trash WHERE id=?', (ident,))
            raise FileNotFoundError('Trash file not found')
        target = unique_path(original)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(stored, target)
        try:
            with self.db:
                self.db.execute('DELETE FROM trash WHERE id=?', (ident,))
        except Exception:
            shutil.move(target, stored)
            raise
        self.scan()
        if str(target) in self.tracks and str(target) not in self.queue:
            self.queue.append(str(target))
        self.remember_queue()
        return target

    def close(self):
        self.db.close()
