"""Turn a folder of audio files into 48 kHz Opus files with tags.

For every file in the input folder (searched recursively):

* already Opus in an Ogg file  -> moved to the output folder (no re-encoding)
* Opus in another container    -> remuxed into .opus (no re-encoding)
* NetEase .ncm                 -> decrypted (ncm2music.py), then converted
* any other audio              -> converted to Opus 48 kHz with ffmpeg/libopus

Tags (title, artist, album, ..., lyrics, cover) are copied into the new file.
Title/artist missing from the tags are taken from the file name, a sibling
``Song.lrc`` is embedded as lyrics, and music-autotag fills in missing lyrics
and covers online. The original is deleted once the new file has been checked.
Every action is recorded in ``<output>/_MusicFilter_logs``.

Merged from the standalone MusicFilter project; shown as the "Music Filter"
page of the app. music-autotag and ncm2music are optional helpers that live in
a separate MusicHandleCode folder (see ``set_handle_dir``).
"""

from __future__ import annotations

import base64
import csv
import datetime as dt
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Optional

from .ffmpeg_tools import TaskCancelled, run_tool

PROJECT_DIR = Path(__file__).resolve().parent.parent
# Folder with music-autotag/ and ncm2music.py. Set from the Music Filter page
# (remembered there) or with the MUSIC_HANDLE_CODE / MUSIC_AUTOTAG_DIR variables.
HANDLE_DIR = Path(os.environ.get("MUSIC_HANDLE_CODE", PROJECT_DIR.parent / "MusicHandleCode"))
AUTOTAG_DIR = Path(os.environ.get("MUSIC_AUTOTAG_DIR", HANDLE_DIR / "music-autotag"))
ENCODE_TIMEOUT_SECONDS = 30 * 60
LOG_DIR_NAME = "_MusicFilter_logs"
PART_SUFFIX = ".musicfilter-part.opus"

AUDIO_EXTS = {
    ".opus", ".ogg", ".oga", ".mp3", ".mp2", ".flac", ".wav", ".wave", ".aif", ".aiff",
    ".aifc", ".m4a", ".m4b", ".mp4", ".aac", ".alac", ".wma", ".ape", ".wv", ".tta",
    ".mpc", ".dsf", ".dff", ".ac3", ".eac3", ".dts", ".mka", ".webm", ".weba", ".caf",
    ".amr", ".3gp", ".au", ".snd", ".ra", ".rm", ".spx", ".tak", ".ofr", ".w64", ".ncm",
}
LOSSLESS_CODECS = {"flac", "alac", "ape", "wavpack", "tta", "tak", "truehd", "mlp", "shorten"}
DONE_RATE = 48000      # fixed output sample rate (Hz)
OPUS_BITRATE = "192k"  # fixed output bitrate for converted files

# ffprobe tag name (lower case) -> Vorbis comment name
TAG_MAP = {
    "title": "TITLE", "artist": "ARTIST", "album": "ALBUM",
    "album_artist": "ALBUMARTIST", "albumartist": "ALBUMARTIST", "album artist": "ALBUMARTIST",
    "date": "DATE", "year": "DATE", "tdrc": "DATE", "tyer": "DATE",
    "track": "TRACKNUMBER", "tracknumber": "TRACKNUMBER",
    "disc": "DISCNUMBER", "discnumber": "DISCNUMBER",
    "tracktotal": "TRACKTOTAL", "totaltracks": "TRACKTOTAL",
    "disctotal": "DISCTOTAL", "totaldiscs": "DISCTOTAL",
    "genre": "GENRE", "composer": "COMPOSER", "comment": "COMMENT", "description": "COMMENT",
    "lyricist": "LYRICIST", "performer": "PERFORMER", "copyright": "COPYRIGHT",
    "publisher": "PUBLISHER", "label": "LABEL", "isrc": "ISRC", "bpm": "BPM", "tbpm": "BPM",
    "language": "LANGUAGE", "conductor": "CONDUCTOR", "grouping": "GROUPING",
}
# technical tags that describe the old file, not the song
DROP_TAGS = {
    "encoder", "encoded_by", "encoder_options", "encoding", "major_brand", "minor_version",
    "compatible_brands", "handler_name", "vendor_id", "creation_time", "duration",
    "metadata_block_picture", "coverart", "coverartmime", "waveformatextensible_channel_mask",
    "media_type", "gapless_playback", "itunsmpb", "itunnorm", "itunpgap",
}
DROP_PREFIXES = ("replaygain_", "r128_", "itunes_", "id3v2_priv", "_statistics", "number_of_")


def _lyrics_key(k: str) -> bool:
    return k.startswith("lyrics") or k in ("unsyncedlyrics", "unsynced lyrics", "uslt")


# --------------------------------------------------------------------------- helpers
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # don't flash console windows on Windows


def _run(cmd: list, binary: bool = False, timeout: Optional[float] = None):
    # stdin closed: ffmpeg otherwise reads the terminal and can stop the program
    return subprocess.run(
        [str(c) for c in cmd], capture_output=True, timeout=timeout, creationflags=_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        **({} if binary else {"text": True, "encoding": "utf-8", "errors": "replace"}),
    )


def find_tool(name: str) -> Optional[str]:
    exe = name + (".exe" if os.name == "nt" else "")
    local = PROJECT_DIR / "bin" / exe
    return str(local) if local.is_file() else shutil.which(name)


def check_tools() -> tuple[Optional[str], Optional[str], str]:
    """(ffmpeg, ffprobe, error message or '')."""
    ffmpeg, ffprobe = find_tool("ffmpeg"), find_tool("ffprobe")
    if not ffmpeg or not ffprobe:
        return ffmpeg, ffprobe, ("ffmpeg/ffprobe not found. Install ffmpeg (Linux: sudo apt install "
                                 "ffmpeg, Windows: winget install Gyan.FFmpeg) or put ffmpeg and "
                                 f"ffprobe into {PROJECT_DIR / 'bin'}")
    enc = _run([ffmpeg, "-hide_banner", "-encoders"]).stdout
    if "libopus" not in enc:
        return ffmpeg, ffprobe, "this ffmpeg was built without libopus; install a full ffmpeg build"
    if importlib.util.find_spec("mutagen") is None:
        return ffmpeg, ffprobe, ("Python package mutagen is missing (needed to copy tags); "
                                 "install it with: pip install -r requirements.txt")
    return ffmpeg, ffprobe, ""


_autotag = None
_ncm = None


def set_handle_dir(path) -> None:
    """Use another MusicHandleCode folder; helpers are looked up again."""
    global HANDLE_DIR, AUTOTAG_DIR, _autotag, _ncm
    new = Path(path).expanduser() if path else HANDLE_DIR
    if new == HANDLE_DIR and _autotag is not None:
        return
    HANDLE_DIR = new
    AUTOTAG_DIR = Path(os.environ.get("MUSIC_AUTOTAG_DIR", HANDLE_DIR / "music-autotag"))
    if _autotag is not None and _autotag.error:
        _autotag = None  # failed before: try again with the new folder
        for name in [m for m in sys.modules if m == "autotag" or m.startswith("autotag.")]:
            del sys.modules[name]
    if not _ncm:
        _ncm = None


def load_autotag():
    """music-autotag as a namespace, or None if it can't be imported."""
    global _autotag
    if _autotag is None:
        if (AUTOTAG_DIR / "autotag").is_dir() and str(AUTOTAG_DIR) not in sys.path:
            sys.path.insert(0, str(AUTOTAG_DIR))
        try:
            from autotag import covers, match, pipeline, tagio
            _autotag = SimpleNamespace(covers=covers, match=match, pipeline=pipeline, tagio=tagio,
                                       error="")
        except Exception as e:  # missing folder or dependency
            _autotag = SimpleNamespace(error=f"{type(e).__name__}: {e}")
    return None if _autotag.error else _autotag


def autotag_error() -> str:
    load_autotag()
    return _autotag.error


def load_ncm():
    global _ncm
    if _ncm is None:
        path = HANDLE_DIR / "ncm2music.py"
        _ncm = False
        if path.is_file():
            spec = importlib.util.spec_from_file_location("ncm2music", path)
            mod = importlib.util.module_from_spec(spec)
            try:
                spec.loader.exec_module(mod)
                _ncm = mod
            except Exception:
                pass
    return _ncm or None


# --------------------------------------------------------------------------- probing
@dataclass
class Probe:
    container: str = ""
    codec: str = ""
    sample_rate: int = 0
    channels: int = 0
    bitrate: int = 0  # bit/s
    duration: float = 0.0
    tags: dict = field(default_factory=dict)  # lower-case keys
    cover_stream: Optional[int] = None  # stream index of the embedded cover

    @property
    def lossless(self) -> bool:
        return self.codec in LOSSLESS_CODECS or self.codec.startswith("pcm_")

    def describe(self) -> str:
        kb = f" {self.bitrate // 1000}k" if self.bitrate else ""
        return f"{self.codec} {self.sample_rate}Hz{kb}"


def probe_file(ffprobe: str, path: Path) -> Probe:
    r = _run([ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
              "-i", path], timeout=120)
    if r.returncode != 0:
        msg = ((r.stderr or "").strip().splitlines() or ["ffprobe failed"])[-1]
        raise RuntimeError(msg.replace(f"{path}: ", ""))
    data = json.loads(r.stdout or "{}")
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if audio is None:
        raise ValueError("no audio stream")
    cover = next((s for s in streams if s.get("codec_type") == "video"
                  and s.get("disposition", {}).get("attached_pic")), None)
    tags: dict = {}
    # Ogg/WebM keep the tags on the audio stream, MP3/M4A/FLAC on the file
    for src in (audio.get("tags") or {}, fmt.get("tags") or {}):
        for k, v in src.items():
            tags.setdefault(k.lower(), v)

    def num(v, kind=int):
        try:
            return kind(v)
        except (TypeError, ValueError):
            return kind(0)

    return Probe(
        container=fmt.get("format_name", ""), codec=audio.get("codec_name", ""),
        sample_rate=num(audio.get("sample_rate")), channels=num(audio.get("channels")),
        bitrate=num(audio.get("bit_rate")) or num(fmt.get("bit_rate")),
        duration=num(audio.get("duration"), float) or num(fmt.get("duration"), float),
        tags=tags, cover_stream=cover.get("index") if cover else None,
    )


# --------------------------------------------------------------------------- tags
def vorbis_tags(tags: dict) -> dict:
    out: dict = {}
    for k, v in tags.items():
        v = str(v).strip()
        if not v or k in DROP_TAGS or k.startswith(DROP_PREFIXES) or _lyrics_key(k):
            continue
        if k == "language" and v.lower() in ("und", "unknown"):
            continue
        name = TAG_MAP.get(k, k.upper().replace(" ", "_"))
        if name in ("TRACKNUMBER", "DISCNUMBER") and "/" in v:
            v, total = (p.strip() for p in v.split("/", 1))
            if total and total != "0":
                out.setdefault("TRACKTOTAL" if name == "TRACKNUMBER" else "DISCTOTAL", [total])
        if v and name not in out:
            out[name] = [v]
    return out


def read_lyrics(path: Path, tags: dict) -> str:
    at = load_autotag()
    if at and path.suffix.lower() in at.tagio.SUPPORTED_EXTENSIONS:
        try:
            text = at.tagio.AudioFile(path).get_lyrics()
            if text.strip():
                return text
        except Exception:
            pass
    for k, v in tags.items():
        if _lyrics_key(k) and str(v).strip():
            return str(v)
    return ""


def extract_cover(ffmpeg: str, path: Path, probe: Probe):
    """The embedded cover as (bytes, mime, width, height), or None."""
    if probe.cover_stream is None:
        return None
    r = _run([ffmpeg, "-v", "error", "-nostdin", "-i", path, "-map", f"0:{probe.cover_stream}",
              "-c", "copy", "-frames:v", "1", "-f", "image2pipe", "pipe:1"], binary=True, timeout=120)
    data = r.stdout if r.returncode == 0 else b""
    if not data:
        return None
    at = load_autotag()
    if at:
        c = at.covers.prepare(data, 1000)  # big covers are shrunk to a 1000 px JPEG
        if c:
            return c.data, c.mime, c.width, c.height
    if data[:3] == b"\xff\xd8\xff":
        return data, "image/jpeg", 0, 0
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return data, "image/png", 0, 0
    return None


def set_cover(tags, cover) -> None:
    from mutagen.flac import Picture
    data, mime, w, h = cover
    pic = Picture()
    pic.type, pic.mime, pic.desc, pic.data = 3, mime, "Cover (front)", data
    pic.width, pic.height, pic.depth = w, h, 24 if w else 0
    for k in ("COVERART", "COVERARTMIME"):
        if k in tags:
            del tags[k]
    tags["METADATA_BLOCK_PICTURE"] = [base64.b64encode(pic.write()).decode("ascii")]


def parse_name(stem: str) -> tuple[str, str]:
    """(artist, title) from 'Artist - Title' style file names."""
    at = load_autotag()
    if at:
        return at.match.parse_filename(stem)
    if " - " in stem:
        a, t = stem.split(" - ", 1)
        return a.strip(), t.strip()
    return "", stem.strip()


def lrc_for(src: Path) -> Optional[Path]:
    for ext in (".lrc", ".LRC"):
        p = src.with_suffix(ext)
        if p.is_file():
            return p
    return None


def read_text(p: Path) -> str:
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "gb18030", "utf-16", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return ""


# --------------------------------------------------------------------------- settings / plan
@dataclass
class Settings:
    input_dir: Path
    output_dir: Path
    workers: int = 4
    on_exists: str = "skip"  # skip | keep-both | overwrite
    online_tags: bool = True  # music-autotag: fetch missing lyrics/covers
    verify: bool = False  # music-autotag: also check existing lyrics/tags (slow)
    dry_run: bool = False
    remove_empty_dirs: bool = True


@dataclass
class Item:
    src: Path
    rel: Path
    probe: Optional[Probe] = None
    action: str = ""  # move | remux | convert | ncm | skip | ignore | error
    dest: Optional[Path] = None
    note: str = ""

    def quality(self) -> tuple:
        """Which file wins when two inputs map to the same output name."""
        p = self.probe
        if self.action == "move":
            return (4, 0)
        if self.action == "remux":
            return (3, 0)
        if self.action == "ncm":
            return (1, 0)
        return (2 if p and p.lossless else 1, p.bitrate if p else 0)


LOG_COLUMNS = ["time", "action", "source", "destination", "source_format", "result_format",
               "tags", "note"]


class RunLog:
    """CSV + text log of every change, written as it happens."""

    def __init__(self, out_dir: Path, dry_run: bool, emit):
        self.emit = emit
        self.dir = out_dir / LOG_DIR_NAME
        self.dir.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        kind = "preview" if dry_run else "run"
        self.csv_path = self.dir / f"{kind}-{stamp}.csv"
        self.txt_path = self.dir / f"{kind}-{stamp}.log"
        self.history = None if dry_run else self.dir / "history.csv"
        self.lock = threading.Lock()
        self._csv = open(self.csv_path, "w", newline="", encoding="utf-8-sig")
        self._w = csv.writer(self._csv)
        self._w.writerow(LOG_COLUMNS)
        self._txt = open(self.txt_path, "w", encoding="utf-8")
        if self.history and not self.history.exists():
            with open(self.history, "w", newline="", encoding="utf-8-sig") as h:
                csv.writer(h).writerow(LOG_COLUMNS)

    def text(self, msg: str) -> None:
        with self.lock:
            self._txt.write(msg + "\n")
            self._txt.flush()
        self.emit("log", text=msg)

    def row(self, action, src, dest="", src_fmt="", dst_fmt="", tags="", note="") -> None:
        row = [dt.datetime.now().isoformat(timespec="seconds"), action, str(src),
               str(dest or ""), src_fmt, dst_fmt, tags, note]
        with self.lock:
            self._w.writerow(row)
            self._csv.flush()
            if self.history:
                with open(self.history, "a", newline="", encoding="utf-8-sig") as h:
                    csv.writer(h).writerow(row)

    def close(self) -> None:
        self._csv.close()
        self._txt.close()


# --------------------------------------------------------------------------- the run
class Converter:
    def __init__(self, settings: Settings, emit: Callable = None, stop: threading.Event = None):
        self.s = settings
        self.emit = emit or (lambda kind, **kw: None)
        self.stop = stop or threading.Event()
        self.counts: Counter = Counter()
        self.lock = threading.Lock()
        self.tagger = None

    # ---- public -----------------------------------------------------------
    def run(self) -> Counter:
        s = self.s
        s.input_dir, s.output_dir = Path(s.input_dir).resolve(), Path(s.output_dir).resolve()
        if not s.input_dir.is_dir():
            raise ValueError(f"input folder does not exist: {s.input_dir}")
        if s.input_dir == s.output_dir:
            raise ValueError("input and output must be different folders")
        self.ffmpeg, self.ffprobe, err = check_tools()
        if err:
            raise RuntimeError(err)
        s.output_dir.mkdir(parents=True, exist_ok=True)
        self.log = RunLog(s.output_dir, s.dry_run, self.emit)
        start = time.monotonic()
        try:
            self._setup_autotag()
            items = self._scan()
            self._probe_all(items)
            self._plan(items)
            self._execute(items)
            if s.remove_empty_dirs and not s.dry_run and not self.stop.is_set():
                self._remove_empty_dirs()
        finally:
            took = time.monotonic() - start
            order = ["moved", "converted", "remuxed", "skipped", "ignored", "error"]
            summary = ", ".join(f"{self.counts[k]} {k}" for k in order if self.counts[k])
            pre = "PREVIEW (nothing changed): " if s.dry_run else ""
            stopped = "  [stopped]" if self.stop.is_set() else ""
            self.log.text(f"\n{pre}{summary or 'no files'} in {took:.0f}s{stopped}")
            self.log.text(f"log: {self.log.csv_path}")
            self.log.close()
        return self.counts

    # ---- phases -----------------------------------------------------------
    def _setup_autotag(self) -> None:
        if not self.s.online_tags:
            return
        at = load_autotag()
        if not at:
            self.log.text(f"! music-autotag not available ({autotag_error()}); "
                          "online lyrics/cover lookup is off")
            return
        opts = at.pipeline.Options(verify=self.s.verify, fill_tags=True, keep_mtime=False,
                                   dry_run=False)
        self.tagger = at.pipeline.Tagger(opts)

    def _scan(self) -> list:
        s = self.s
        self.log.text(f"Input:  {s.input_dir}\nOutput: {s.output_dir}\n"
                      f"Opus {DONE_RATE} Hz {OPUS_BITRATE}, {s.workers} jobs, if output exists: {s.on_exists}"
                      f"{', online lyrics/covers' if self.tagger else ''}"
                      f"{' (verify existing)' if self.tagger and s.verify else ''}")
        items = []
        for root, dirs, files in os.walk(s.input_dir):
            rootp = Path(root)
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != LOG_DIR_NAME
                             and (rootp / d).resolve() != s.output_dir)
            for name in sorted(files):
                p = rootp / name
                if name.endswith(PART_SUFFIX) or name.startswith("."):
                    continue
                if p.suffix.lower() in AUDIO_EXTS:
                    items.append(Item(p, p.relative_to(s.input_dir)))
        self.log.text(f"found {len(items)} audio files")
        return items

    def _probe_all(self, items: list) -> None:
        total = len(items)
        done = [0]

        def one(it: Item):
            if self.stop.is_set():
                return
            if it.src.suffix.lower() == ".ncm":
                if load_ncm():
                    it.action = "ncm"
                else:
                    it.action, it.note = "error", f"ncm2music.py not found in {HANDLE_DIR}"
            else:
                try:
                    it.probe = probe_file(self.ffprobe, it.src)
                    p = it.probe
                    if p.codec == "opus" and "ogg" in p.container:
                        it.action = "move"
                    elif p.codec == "opus":
                        it.action = "remux"
                    else:
                        it.action = "convert"
                except ValueError as e:
                    it.action, it.note = "ignore", str(e)
                except Exception as e:
                    it.action, it.note = "error", f"can't read: {e}"
            with self.lock:
                done[0] += 1
                self.emit("progress", phase="Reading files", done=done[0], total=total)

        with ThreadPoolExecutor(max(2, self.s.workers * 2)) as pool:
            list(pool.map(one, items))

    def _plan(self, items: list) -> None:
        """Pick each output path; the best source wins a name clash."""
        s = self.s
        taken: dict = {}
        live = [i for i in items if i.action in ("move", "remux", "convert", "ncm")]
        for it in sorted(live, key=lambda i: (tuple(-q for q in i.quality()), str(i.rel))):
            dest = s.output_dir / it.rel.parent / (it.rel.stem + ".opus")
            key = os.path.normcase(str(dest))
            if key in taken or dest.exists():
                if s.on_exists == "skip":
                    it.action = "skip"
                    it.note = (f"same output name as {taken[key].name}" if key in taken
                               else "already in output folder")
                    it.dest = dest
                    continue
                if key in taken or s.on_exists == "keep-both":
                    n = 2
                    while True:
                        cand = dest.with_name(f"{dest.stem} ({n}).opus")
                        ck = os.path.normcase(str(cand))
                        if ck not in taken and not cand.exists():
                            dest, key = cand, ck
                            break
                        n += 1
                else:
                    it.note = "replaced existing output file"
            taken[key] = it.src
            it.dest = dest

    def _execute(self, items: list) -> None:
        total = len(items)
        done = [0]

        def one(it: Item):
            if self.stop.is_set():
                return
            try:
                self._handle(it)
            except TaskCancelled:
                return  # stopped mid-file: the source is untouched, nothing to record
            except Exception as e:
                self._record("error", it, note=f"{type(e).__name__}: {e}")
            with self.lock:
                done[0] += 1
                self.emit("progress", phase="Processing", done=done[0], total=total,
                          counts=dict(self.counts))

        with ThreadPoolExecutor(max(1, self.s.workers)) as pool:
            list(pool.map(one, items))

    # ---- one file ---------------------------------------------------------
    def _record(self, action: str, it: Item, dest=None, dst_fmt="", tags="", note=""):
        word = {"move": "moved", "convert": "converted", "remux": "remuxed", "ncm": "converted",
                "skip": "skipped", "ignore": "ignored", "error": "error"}.get(action, action)
        if self.s.dry_run and word in ("moved", "converted", "remuxed"):
            word_log = "would-" + {"moved": "move", "converted": "convert", "remuxed": "remux"}[word]
        else:
            word_log = word
        with self.lock:
            self.counts[word] += 1
        src_fmt = it.probe.describe() if it.probe else it.src.suffix.lstrip(".")
        note = note or it.note
        self.log.row(word_log, it.src, dest, src_fmt, dst_fmt, tags, note)
        mark = {"moved": ">", "converted": "+", "remuxed": "+", "skipped": "=", "ignored": "·",
                "error": "!"}[word]
        target = f"  ->  {dest.relative_to(self.s.output_dir)}" if dest else ""
        extra = "  ".join(x for x in (tags, note) if x)
        self.log.text(f"{mark} {word_log:<14} {it.rel}{target}" + (f"  [{extra}]" if extra else ""))

    def _handle(self, it: Item) -> None:
        s = self.s
        if it.action in ("skip", "ignore", "error"):
            self._record(it.action, it, it.dest if it.action == "skip" else None)
            return
        dst_fmt = f"opus 48000Hz {'(as is)' if it.action in ('move', 'remux') else OPUS_BITRATE}"
        if s.dry_run:
            self._record(it.action, it, it.dest, dst_fmt)
            return

        dest: Path = it.dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        notes = [it.note] if it.note else []
        tmpdir = None
        try:
            if it.action == "move":
                if dest.exists():  # on_exists == overwrite
                    dest.unlink()
                shutil.move(str(it.src), str(dest))
            else:
                work, probe = it.src, it.probe
                if it.action == "ncm":
                    tmpdir = Path(tempfile.mkdtemp(prefix="musicfilter-"))
                    status, msg = load_ncm().decrypt_ncm(it.src, tmpdir, overwrite=True)
                    if status != "ok":
                        raise RuntimeError(msg)
                    work = next(p for p in tmpdir.iterdir() if p.is_file())
                    probe = it.probe = probe_file(self.ffprobe, work)
                    notes.append(f"ncm decrypted ({work.suffix.lstrip('.')})")
                self._encode(work, probe, dest, copy=it.action == "remux", notes=notes)
                it.src.unlink()
            notes += self._finish_tags(dest, it.src)
            tag_info = self._online_tags(dest)
        finally:
            if tmpdir:
                shutil.rmtree(tmpdir, ignore_errors=True)
        self._record(it.action, it, dest, dst_fmt, tag_info, "; ".join(n for n in notes if n))

    def _encode(self, src: Path, probe: Probe, dest: Path, copy: bool, notes: list) -> None:
        tmp = dest.with_name(dest.stem + PART_SUFFIX)
        cmd = [self.ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", src,
               "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1"]
        if copy:
            cmd += ["-c:a", "copy"]
        else:
            cmd += ["-c:a", "libopus", "-b:a", OPUS_BITRATE, "-vbr", "on",
                    "-compression_level", "10", "-ar", str(DONE_RATE)]
            if probe.channels > 2:
                cmd += ["-ac", "2"]
                notes.append(f"downmixed {probe.channels}ch to stereo")
        cmd += ["-f", "opus", tmp]
        try:
            # killed at once when Stop is pressed; never hangs on a bad file
            r = run_tool([str(c) for c in cmd], ENCODE_TIMEOUT_SECONDS, self.stop, low_priority=True)
            if r.returncode != 0:
                raise RuntimeError("ffmpeg: " + (r.stderr.strip().splitlines() or ["failed"])[-1])
            out = probe_file(self.ffprobe, tmp)
            if out.codec != "opus" or out.sample_rate != DONE_RATE:
                raise RuntimeError(f"output check failed: {out.describe()}")
            if probe.duration > 0 and abs(out.duration - probe.duration) > max(2.0, probe.duration * 0.02):
                raise RuntimeError(f"output length {out.duration:.1f}s differs from source "
                                   f"{probe.duration:.1f}s; source kept")
            self._copy_tags(src, probe, tmp)
            os.replace(tmp, dest)
        finally:
            if tmp.exists():
                tmp.unlink()

    def _copy_tags(self, src: Path, probe: Probe, out: Path) -> None:
        from mutagen.oggopus import OggOpus
        f = OggOpus(out)
        if f.tags is None:
            f.add_tags()
        f.tags.clear()
        for k, v in vorbis_tags(probe.tags).items():
            f.tags[k] = v
        lyrics = read_lyrics(src, probe.tags)
        if lyrics:
            f.tags["LYRICS"] = [lyrics]
        cover = extract_cover(self.ffmpeg, src, probe)
        if cover:
            set_cover(f.tags, cover)
        f.save()

    def _finish_tags(self, dest: Path, original: Path) -> list:
        """Fill title/artist from the file name and lyrics from a sibling .lrc."""
        from mutagen.oggopus import OggOpus
        notes = []
        f = OggOpus(dest)
        if f.tags is None:
            f.add_tags()
        t = f.tags
        changed = False
        if not t.get("TITLE") or not t.get("ARTIST"):
            artist, title = parse_name(original.stem)
            if not t.get("TITLE") and title:
                t["TITLE"] = [title]
                changed = True
                notes.append("title from file name")
            if not t.get("ARTIST") and artist:
                t["ARTIST"] = [artist]
                changed = True
                notes.append("artist from file name")
        lrc = lrc_for(original)
        if lrc:
            if not any(str(v).strip() for v in t.get("LYRICS", [])):
                text = read_text(lrc).strip()
                if text:
                    t["LYRICS"] = [text]
                    changed = True
                    notes.append(f"lyrics from {lrc.name}")
            if changed or t.get("LYRICS"):
                lrc.unlink()  # embedded now; the .lrc is not needed any more
        if changed:
            f.save()
        return notes

    def _online_tags(self, dest: Path) -> str:
        if not self.tagger or self.stop.is_set():
            return ""
        r = self.tagger.process(dest)
        if r.status == "error":
            return f"autotag error: {r.reason}"
        parts = []
        if r.lyrics:
            parts.append(f"lyrics:{r.lyrics}" + (f"({r.lyrics_source})" if r.lyrics_source else ""))
        if r.cover:
            parts.append(f"cover:{r.cover}" + (f"({r.cover_source})" if r.cover_source else ""))
        if r.tags:
            parts.append(f"tags:{r.tags}")
        if not parts:
            return "complete"  # already had lyrics and cover
        return " ".join(parts)

    def _remove_empty_dirs(self) -> None:
        junk = {"thumbs.db", "desktop.ini", ".ds_store"}
        for root, dirs, files in os.walk(self.s.input_dir, topdown=False):
            p = Path(root)
            if p == self.s.input_dir or p == self.s.output_dir or self.s.output_dir in p.parents:
                continue
            try:
                left = list(p.iterdir())
                if all(x.is_file() and x.name.lower() in junk for x in left):
                    for x in left:
                        x.unlink()
                    p.rmdir()
                    self.log.row("removed-empty-folder", p)
            except OSError:
                pass
