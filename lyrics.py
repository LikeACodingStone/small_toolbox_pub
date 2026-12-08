"""Song lyrics: sidecar Song.lrc / Song.txt, else lyrics embedded in the audio file (no GUI dependency).

Timed lines come from LRC timestamps; untimed lyrics are scrolled in proportion to playback.
"""
import re
from pathlib import Path

STAMP = re.compile(r'\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]')
OFFSET = re.compile(r'\[offset:\s*([+-]?\d+)\]', re.IGNORECASE)
TAG = re.compile(r'^\[[a-zA-Z]+:.*\]$')


class Lyrics:
    def __init__(self, lines=(), timed=False, source=''):
        self.lines = list(lines)      # [(seconds or None, text)]
        self.timed = timed
        self.source = source

    def __bool__(self):
        return bool(self.lines)

    def line_at(self, seconds):
        """Index of the line being sung at `seconds`, or -1 before the first timed line."""
        found = -1
        if self.timed:
            for i, (t, _) in enumerate(self.lines):
                if t > seconds:
                    break
                found = i
        return found


NONE = Lyrics()


def parse(text, source=''):
    if not text:
        return NONE
    offset = 0
    m = OFFSET.search(text)
    if m:
        offset = int(m.group(1))
    timed, plain = [], []
    for raw in text.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        line = raw.strip()
        times, end = [], 0
        for m in STAMP.finditer(line):
            if m.start() != end:
                break
            ms = (int(m.group(1)) * 60 + int(m.group(2))) * 1000
            if m.group(3):
                f = m.group(3)
                ms += int(f) * {1: 100, 2: 10, 3: 1}[len(f)]
            times.append(max(0, ms - offset) / 1000)
            end = m.end()
        if times:
            words = line[end:].strip()
            timed.extend((t, words) for t in times)
        elif not TAG.match(line):
            plain.append((None, line))
    if timed:
        return Lyrics(sorted(timed, key=lambda item: item[0]), True, source)
    while plain and not plain[0][1]:
        plain.pop(0)
    while plain and not plain[-1][1]:
        plain.pop()
    return Lyrics(plain, False, source) if plain else NONE


def decode(data):
    """BOM-aware decoding; strict UTF-8, then GBK (common for Chinese lyric files)."""
    for bom, codec in ((b'\xef\xbb\xbf', 'utf-8'), (b'\xff\xfe', 'utf-16-le'), (b'\xfe\xff', 'utf-16-be')):
        if data.startswith(bom):
            return data[len(bom):].decode(codec, 'replace')
    for codec in ('utf-8', 'gbk'):
        try:
            return data.decode(codec)
        except UnicodeDecodeError:
            pass
    return data.decode('latin-1')


def embedded(path):
    """Lyrics text stored in tags: ID3 USLT, Vorbis/FLAC/Opus LYRICS, MP4 ©lyr."""
    tags = None
    try:
        from mutagen import File
        tags = getattr(File(path), 'tags', None)
    except Exception:
        pass
    if not tags:
        try:  # MP3 whose audio frames mutagen cannot identify still has readable ID3 tags
            from mutagen.id3 import ID3
            tags = ID3(path)
        except Exception:
            return None
    if not tags:
        return None
    try:
        for key in tags.keys():
            if str(key).startswith('USLT'):
                return str(tags[key].text)
        for key in ('lyrics', 'unsyncedlyrics', 'LYRICS', 'UNSYNCEDLYRICS', '\xa9lyr'):
            if key in tags:
                value = tags[key]
                return str(value[0] if isinstance(value, list) else value)
    except Exception:
        return None
    return None


def load(path):
    path = Path(path)
    for ext in ('.lrc', '.txt'):
        for candidate in (path.with_suffix(ext), path.with_suffix(ext.upper())):
            try:
                if candidate.is_file():
                    result = parse(decode(candidate.read_bytes()[:512 * 1024]), ext[1:].upper())
                    if result:
                        return result
            except OSError:
                pass
    text = embedded(path)
    return parse(text, 'EMBEDDED') if text else NONE
