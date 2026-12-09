"""Copy tag information (title, artist, album, …, cover, lyrics) from one song file to another.

Only tags change; the audio is untouched. The target is edited as a temporary
local copy, checked, and then put back in place, so a failure never leaves a
half-written song behind.
"""
import base64
import logging
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple

import mutagen
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3, USLT, Frames, ID3NoHeaderError

from .storage import BaseStorage, StorageError
from .tag_compare import (
    ID3_FRAMES,
    LYRICS_KEYS,
    TEXT_FIELDS,
    VORBIS_KEYS,
    diff_infos,
    info_from_local_file,
)

LOGGER = logging.getLogger(__name__)
ID3_EXTENSIONS = {".mp3", ".aac"}


class TagSyncError(StorageError):
    pass


@dataclass
class FullTags:
    text: Dict[str, List[str]] = field(default_factory=dict)
    pictures: List[Picture] = field(default_factory=list)
    lyrics: List[Tuple[str, str]] = field(default_factory=list)  # (Vorbis key or "", text)


def _picture_from_apic(frame: APIC) -> Picture:
    picture = Picture()
    picture.type = frame.type
    picture.mime = frame.mime
    picture.desc = frame.desc
    picture.data = frame.data
    return picture


def _load_id3(path: str) -> ID3:
    try:
        return ID3(path)
    except ID3NoHeaderError:
        return ID3()


def read_full_tags(path: str) -> FullTags:
    tags = FullTags()
    if Path(path).suffix.casefold() in ID3_EXTENSIONS:
        id3 = _load_id3(path)
        for name, frame_id in ID3_FRAMES.items():
            for frame in id3.getall(frame_id):
                values = frame.genres if frame_id == "TCON" else [str(text) for text in frame.text]
                tags.text.setdefault(name, []).extend(values)
        tags.pictures = [_picture_from_apic(frame) for frame in id3.getall("APIC")]
        tags.lyrics = [("", frame.text) for frame in id3.getall("USLT")]
        for frame in id3.getall("TXXX"):
            if frame.desc.upper().startswith(LYRICS_KEYS):
                tags.lyrics.extend(("", text) for text in frame.text)
        return tags

    audio = mutagen.File(path)
    if audio is None or audio.tags is None:
        if audio is None:
            raise TagSyncError(f"Unsupported audio file: {Path(path).name}")
        return tags
    reverse = {key: name for name, key in VORBIS_KEYS.items()}
    for key, value in audio.tags:
        upper = key.upper()
        if upper in reverse:
            tags.text.setdefault(reverse[upper], []).append(value)
        elif upper == "METADATA_BLOCK_PICTURE":
            tags.pictures.append(Picture(base64.b64decode(value)))
        elif upper == "COVERART":
            picture = Picture()
            picture.type = 3
            picture.data = base64.b64decode(value)
            tags.pictures.append(picture)
        elif upper.startswith(LYRICS_KEYS):
            tags.lyrics.append((upper, value))
    if isinstance(audio, FLAC):
        tags.pictures.extend(audio.pictures)
    return tags


def write_full_tags(path: str, tags: FullTags) -> None:
    """Make the compared tags of path equal to tags; other tags are kept."""
    if Path(path).suffix.casefold() in ID3_EXTENSIONS:
        id3 = _load_id3(path)
        for frame_id in list(ID3_FRAMES.values()) + ["APIC", "USLT"]:
            id3.delall(frame_id)
        for key in [key for key in id3.keys() if key.startswith("TXXX:") and key[5:].upper().startswith(LYRICS_KEYS)]:
            del id3[key]
        for name, frame_id in ID3_FRAMES.items():
            values = tags.text.get(name)
            if values:
                id3.add(Frames[frame_id](encoding=3, text=values))
        for number, picture in enumerate(tags.pictures):
            desc = picture.desc if picture.desc else ("" if number == 0 else f"cover {number + 1}")
            id3.add(APIC(encoding=3, mime=picture.mime or "image/jpeg", type=picture.type, desc=desc, data=picture.data))
        for number, (_, text) in enumerate(tags.lyrics):
            id3.add(USLT(encoding=3, lang="eng", desc="" if number == 0 else f"lyrics {number + 1}", text=text))
        id3.save(path)
        return

    audio = mutagen.File(path)
    if audio is None:
        raise TagSyncError(f"Unsupported audio file: {Path(path).name}")
    if audio.tags is None:
        audio.add_tags()
    for key in list(audio.tags.keys()):
        upper = key.upper()
        if upper in VORBIS_KEYS.values() or upper in ("METADATA_BLOCK_PICTURE", "COVERART") or upper.startswith(LYRICS_KEYS):
            del audio.tags[key]
    for name, key in VORBIS_KEYS.items():
        values = tags.text.get(name)
        if values:
            audio.tags[key] = list(values)
    grouped: Dict[str, List[str]] = {}
    for key, text in tags.lyrics:
        grouped.setdefault(key or "LYRICS", []).append(text)
    for key, values in grouped.items():
        audio.tags[key] = values
    if isinstance(audio, FLAC):
        audio.clear_pictures()
        for picture in tags.pictures:
            audio.add_picture(picture)
    elif tags.pictures:
        audio.tags["METADATA_BLOCK_PICTURE"] = [base64.b64encode(picture.write()).decode("ascii") for picture in tags.pictures]
    audio.save()


def copy_tags(
    source_storage: BaseStorage,
    source_path: str,
    target_storage: BaseStorage,
    target_path: str,
) -> None:
    """Copy the compared tags of one song file onto another (any supported formats)."""
    LOGGER.info("Copying tags %s -> %s", source_path, target_path)
    with tempfile.TemporaryDirectory(prefix="aft_tags_") as temp_dir:
        source_local = os.path.join(temp_dir, "source" + Path(source_path).suffix.casefold())
        target_local = os.path.join(temp_dir, "target" + Path(target_path).suffix.casefold())
        source_storage.fetch_file(source_path, source_local)
        target_storage.fetch_file(target_path, target_local)
        try:
            write_full_tags(target_local, read_full_tags(source_local))
        except TagSyncError:
            raise
        except Exception as exc:
            raise TagSyncError(f"Cannot write tags: {exc}") from exc
        still_different = [
            row.label
            for row in diff_infos(info_from_local_file(source_local), info_from_local_file(target_local))
            if row.differs
        ]
        if still_different:
            raise TagSyncError(f"Tags still differ after copying: {', '.join(still_different)}")
        target_storage.replace_file(target_path, target_local)


__all__ = ["TEXT_FIELDS", "TagSyncError", "copy_tags", "read_full_tags", "write_full_tags"]
