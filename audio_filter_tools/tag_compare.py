"""'Tag info' comparison: for songs on both sides, are their tags the same?

Compared fields: title, artist, album, album artist, date, genre, track, disc,
composer, the embedded cover image and the lyrics.

Only the tag block at the start of each file is read (ID3 for mp3/aac, metadata
blocks for FLAC, the comment packet for Ogg Opus), never the audio itself, so a
song costs a few hundred KB instead of the whole file.
"""
import base64
import hashlib
import io
import logging
import struct
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from mutagen._vorbis import VComment
from mutagen.flac import Picture
from mutagen.id3 import ID3

from .models import SongRecord
from .storage import BaseStorage

LOGGER = logging.getLogger(__name__)

FIRST_READ_BYTES = 512 * 1024  # covers most songs' tag blocks in one read
MAX_TAG_BYTES = 64 * 1024 * 1024
LYRICS_KEYS = ("LYRICS", "UNSYNCEDLYRICS", "UNSYNCED LYRICS")

# (field, label) in display order; cover and lyrics are compared too.
TEXT_FIELDS = [
    ("title", "Title"),
    ("artist", "Artist"),
    ("album", "Album"),
    ("albumartist", "Album artist"),
    ("date", "Date"),
    ("genre", "Genre"),
    ("track", "Track"),
    ("disc", "Disc"),
    ("composer", "Composer"),
]
VORBIS_KEYS = {
    "title": "TITLE",
    "artist": "ARTIST",
    "album": "ALBUM",
    "albumartist": "ALBUMARTIST",
    "date": "DATE",
    "genre": "GENRE",
    "track": "TRACKNUMBER",
    "disc": "DISCNUMBER",
    "composer": "COMPOSER",
}
VORBIS_FIELDS = {key: name for name, key in VORBIS_KEYS.items()}
ID3_FRAMES = {
    "title": "TIT2",
    "artist": "TPE1",
    "album": "TALB",
    "albumartist": "TPE2",
    "date": "TDRC",
    "genre": "TCON",
    "track": "TRCK",
    "disc": "TPOS",
    "composer": "TCOM",
}


class NeedMore(Exception):
    """The tag block continues past the bytes read so far."""

    def __init__(self, size: int):
        super().__init__(size)
        self.size = size


@dataclass(frozen=True)
class TagInfo:
    fields: Tuple[Tuple[str, str], ...] = ()  # (field, normalised value) for non-empty fields
    cover: Optional[str] = None  # sha1 of the embedded image(s)
    cover_desc: str = ""
    lyrics: Optional[str] = None  # sha1 of the normalised lyrics
    lyrics_desc: str = ""
    error: Optional[str] = None

    def value(self, name: str) -> str:
        return dict(self.fields).get(name, "")

    def compare_key(self) -> tuple:
        return (self.fields, self.cover, self.lyrics)


@dataclass
class FieldDiff:
    label: str
    a_text: str
    b_text: str
    differs: bool


@dataclass
class Difference:
    key: Tuple[str, str]
    a_record: SongRecord
    b_record: SongRecord
    detail: str
    labels: List[str] = field(default_factory=list)
    rows: List[FieldDiff] = field(default_factory=list)


@dataclass
class _Collected:
    text: Dict[str, List[str]] = field(default_factory=dict)
    images: List[Tuple[str, bytes]] = field(default_factory=list)  # (mime, data)
    lyrics: List[str] = field(default_factory=list)


# --------------------------------------------------------------------------- normalising


def _clean(value) -> str:
    return " ".join(unicodedata.normalize("NFC", str(value)).split())


def _number(value: str) -> str:
    head = value.split("/")[0].strip()
    return str(int(head)) if head.isdigit() else head


def _normalise_lyrics(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.strip() for line in text.split("\n") if line.strip())


def _sha1(chunks: Iterable[bytes]) -> Optional[str]:
    digests = sorted(hashlib.sha1(chunk).hexdigest() for chunk in chunks if chunk)
    if not digests:
        return None
    return hashlib.sha1("|".join(digests).encode()).hexdigest()


def _info(collected: _Collected) -> TagInfo:
    fields = []
    for name, _ in TEXT_FIELDS:
        values = [_clean(value) for value in collected.text.get(name, []) if _clean(value)]
        if name in ("track", "disc"):
            values = [_number(value) for value in values]
        if values:
            fields.append((name, "; ".join(values)))
    images = [data for _, data in collected.images if data]
    cover_desc = ""
    if images:
        mime = collected.images[0][0] or "image"
        cover_desc = f"{mime}, {max(1, round(len(images[0]) / 1024))} KB"
        if len(images) > 1:
            cover_desc += f" (+{len(images) - 1} more)"
    lyrics = [_normalise_lyrics(text) for text in collected.lyrics]
    lyrics = [text for text in lyrics if text]
    lyrics_desc = ""
    if lyrics:
        lines = lyrics[0].split("\n")
        first = lines[0] if len(lines[0]) <= 40 else lines[0][:39] + "…"
        lyrics_desc = f"“{first}” … {sum(len(text.split(chr(10))) for text in lyrics)} lines"
    return TagInfo(
        fields=tuple(fields),
        cover=_sha1(images),
        cover_desc=cover_desc,
        lyrics=_sha1(text.encode("utf-8") for text in lyrics),
        lyrics_desc=lyrics_desc,
    )


# --------------------------------------------------------------------------- parsing tag blocks


def _vorbis_fields(comment: VComment, out: _Collected) -> None:
    for key, value in comment:
        upper = key.upper()
        if upper in VORBIS_FIELDS:
            out.text.setdefault(VORBIS_FIELDS[upper], []).append(value)
        elif upper == "METADATA_BLOCK_PICTURE":
            try:
                picture = Picture(base64.b64decode(value))
                out.images.append((picture.mime, picture.data))
            except Exception:  # broken picture block: compare its raw text instead
                out.images.append(("", value.encode("utf-8", errors="replace")))
        elif upper == "COVERART":
            try:
                out.images.append(("", base64.b64decode(value)))
            except Exception:
                out.images.append(("", value.encode("utf-8", errors="replace")))
        elif upper.startswith(LYRICS_KEYS):
            out.lyrics.append(value)


def id3_collect(tags: ID3, out: _Collected) -> None:
    for name, frame_id in ID3_FRAMES.items():
        for frame in tags.getall(frame_id):
            values = frame.genres if frame_id == "TCON" else [str(text) for text in frame.text]
            out.text.setdefault(name, []).extend(values)
    out.images.extend((frame.mime, frame.data) for frame in tags.getall("APIC"))
    out.lyrics.extend(frame.text for frame in tags.getall("USLT"))
    for frame in tags.getall("TXXX"):
        if frame.desc.upper().startswith(LYRICS_KEYS):
            out.lyrics.extend(frame.text)


def _id3_size(data: bytes) -> int:
    size = 0
    for byte in data[6:10]:
        size = (size << 7) | (byte & 0x7F)
    footer = 10 if data[5] & 0x10 else 0
    return 10 + size + footer


def _parse_flac(data: bytes, start: int, out: _Collected) -> None:
    pos = start + 4
    while True:
        if pos + 4 > len(data):
            raise NeedMore(pos + 4)
        header = data[pos]
        length = struct.unpack(">I", b"\0" + data[pos + 1:pos + 4])[0]
        end = pos + 4 + length
        if end > len(data):
            raise NeedMore(end + 4)
        block_type = header & 0x7F
        block = data[pos + 4:end]
        if block_type == 6:
            picture = Picture(block)
            out.images.append((picture.mime, picture.data))
        elif block_type == 4:
            _vorbis_fields(VComment(block, framing=False), out)
        if header & 0x80:
            return
        pos = end


def _ogg_comment_packet(data: bytes, file_size: int) -> bytes:
    """Return the second Ogg packet (OpusTags / Vorbis comment), joined across pages."""
    pos = 0
    packets = 0
    current = bytearray()
    while pos + 27 <= len(data):
        if data[pos:pos + 4] != b"OggS":
            raise ValueError("Damaged Ogg page")
        segments = data[pos + 26]
        body = pos + 27 + segments
        if body > len(data):
            break
        lacing = data[pos + 27:body]
        if body + sum(lacing) > len(data):
            break
        offset = body
        for value in lacing:
            if packets == 1:
                current += data[offset:offset + value]
            offset += value
            if value < 255:
                packets += 1
                if packets == 2:
                    return bytes(current)
        pos = offset
    if len(data) >= file_size:
        raise ValueError("Ogg comment packet not found")
    raise NeedMore(max(len(data) * 4, 2 * 1024 * 1024))


def info_from_head(data: bytes, file_size: int) -> TagInfo:
    """Read the tags from the leading bytes of an audio file.

    Raises NeedMore(n) when at least n leading bytes are needed.
    """
    out = _Collected()
    pos = 0
    if data[:3] == b"ID3":
        if len(data) < 10:
            raise NeedMore(10)
        tag_end = _id3_size(data)
        if tag_end > len(data) and len(data) < file_size:
            raise NeedMore(tag_end)
        id3_collect(ID3(io.BytesIO(data[:tag_end])), out)
        pos = tag_end
    if data[pos:pos + 4] == b"fLaC":
        _parse_flac(data, pos, out)
    elif data[:4] == b"OggS":
        packet = _ogg_comment_packet(data, file_size)
        if packet.startswith(b"OpusTags"):
            _vorbis_fields(VComment(packet[8:], framing=False), out)
        elif packet.startswith(b"\x03vorbis"):
            _vorbis_fields(VComment(packet[7:]), out)
    # mp3 / aac without ID3 carry no tags: an empty TagInfo.
    return _info(out)


def info_from_local_file(path: str) -> TagInfo:
    with open(path, "rb") as handle:
        data = handle.read()
    return info_from_head(data, len(data))


def read_tag_infos(
    storage: BaseStorage,
    paths: List[str],
    progress: Optional[Callable[[int, int], None]] = None,
    control=None,
) -> Dict[str, TagInfo]:
    results: Dict[str, TagInfo] = {}
    pending = {path: FIRST_READ_BYTES for path in paths}
    total = len(paths)
    while pending:
        next_round: Dict[str, int] = {}
        for path, head in storage.read_heads(pending, control):
            if head.error:
                results[path] = TagInfo(error=head.error)
            else:
                try:
                    results[path] = info_from_head(head.data, head.size)
                except NeedMore as more:
                    wanted = min(more.size, head.size)
                    if wanted <= len(head.data) or wanted > MAX_TAG_BYTES:
                        results[path] = TagInfo(error=f"Tag block too large or damaged ({more.size} bytes)")
                    else:
                        next_round[path] = wanted
                        continue
                except Exception as exc:  # damaged tags must not stop the whole comparison
                    LOGGER.debug("Cannot read tags of %s: %s", path, exc, exc_info=True)
                    results[path] = TagInfo(error=f"Cannot read tags: {exc}")
            if progress:
                progress(len(results), total)
        pending = next_round
    return results


# --------------------------------------------------------------------------- comparing


def diff_infos(a: TagInfo, b: TagInfo) -> List[FieldDiff]:
    rows = []
    for name, label in TEXT_FIELDS:
        a_value, b_value = a.value(name), b.value(name)
        rows.append(FieldDiff(label, a_value or "—", b_value or "—", a_value != b_value))
    rows.append(FieldDiff("Cover", a.cover_desc or "—", b.cover_desc or "—", a.cover != b.cover))
    if a.cover and b.cover and a.cover != b.cover and a.cover_desc == b.cover_desc:
        rows[-1].b_text += " (different image)"
    rows.append(FieldDiff("Lyrics", a.lyrics_desc or "—", b.lyrics_desc or "—", a.lyrics != b.lyrics))
    if a.lyrics and b.lyrics and a.lyrics != b.lyrics and a.lyrics_desc == b.lyrics_desc:
        rows[-1].b_text += " (different text)"
    return rows


def describe(labels: List[str]) -> str:
    if not labels:
        return "Same tags"
    if len(labels) == 1:
        return f"{labels[0]} differs"
    if len(labels) <= 3:
        return f"{', '.join(labels[:-1])} and {labels[-1]} differ"
    return f"{', '.join(labels[:2])} and {len(labels) - 2} more differ"


def compare_tags(
    groups: List[Tuple[Tuple[str, str], List[SongRecord], List[SongRecord]]],
    a_storage: BaseStorage,
    b_storage: BaseStorage,
    progress: Optional[Callable[[str, int, int], None]] = None,
    control=None,
) -> Tuple[List[Difference], int]:
    """Split name-matched songs into (songs whose tags differ, number with the same tags)."""
    a_paths = [record.path for _, a_records, _ in groups for record in a_records]
    b_paths = [record.path for _, _, b_records in groups for record in b_records]

    def side_progress(side: str):
        return (lambda done, total: progress(side, done, total)) if progress else None

    a_infos = read_tag_infos(a_storage, a_paths, side_progress("A"), control)
    b_infos = read_tag_infos(b_storage, b_paths, side_progress("B"), control)

    differences: List[Difference] = []
    same = 0
    for key, a_records, b_records in groups:
        best = None
        for a_record in a_records:
            for b_record in b_records:
                a_info, b_info = a_infos[a_record.path], b_infos[b_record.path]
                if a_info.error or b_info.error:
                    side = "A" if a_info.error else "B"
                    candidate = (99, a_record, b_record, [], f"Tags unreadable on {side}: {a_info.error or b_info.error}")
                else:
                    rows = diff_infos(a_info, b_info)
                    labels = [row.label for row in rows if row.differs]
                    candidate = (len(labels), a_record, b_record, rows, describe(labels))
                if best is None or candidate[0] < best[0]:
                    best = candidate
        count, a_record, b_record, rows, detail = best
        if count == 0:
            same += 1
            continue
        labels = [row.label for row in rows if row.differs]
        differences.append(Difference(key, a_record, b_record, detail, labels, rows))
    LOGGER.info("Tag comparison: %s with the same tags, %s different", same, len(differences))
    return differences, same
