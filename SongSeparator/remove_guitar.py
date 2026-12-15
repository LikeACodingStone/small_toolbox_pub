#!/usr/bin/env python3
"""Mix every stem except guitar into one backing track per song.

Reads  <data>/stems/<song>/<stem>.opus   (never modified)
Writes <data>/no_guitar/<song>.opus       (existing files are skipped)

Usage: venv/bin/python remove_guitar.py [--limit N] [--jobs N]
"""
import argparse
import os
import subprocess
from multiprocessing import Pool
from pathlib import Path

import numpy as np

DATA = Path(os.environ.get("SONGTOTAB_DATA", Path(__file__).resolve().parent.parent / "SongToTabData"))  # generated files live outside the project
STEMS_DIR = DATA / "stems"
OUT_DIR = DATA / "no_guitar"
RATE = 24000
BITRATE = "128k"


def ffmpeg(args, data=None):
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin" if data is None else "-y", *args],
                       input=data, capture_output=True)
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors="replace").strip())
    return r.stdout


def mix_song(song_dir):
    out = OUT_DIR / f"{song_dir.name}.opus"
    if out.exists():
        return "skipped", song_dir.name, ""
    tmp = OUT_DIR / f".part-{os.getpid()}.opus"
    try:
        stems = [f for f in sorted(song_dir.glob("*.opus")) if f.name != "guitar.opus"]
        if not stems:
            return "empty", song_dir.name, "no stem other than guitar"
        mix = np.zeros((0, 2), np.float32)
        for f in stems:
            raw = ffmpeg(["-i", str(f), "-f", "f32le", "-ac", "2", "-ar", str(RATE), "-"])
            a = np.frombuffer(raw, np.float32).reshape(-1, 2)
            if len(a) > len(mix):
                mix = np.pad(mix, ((0, len(a) - len(mix)), (0, 0)))
            mix[: len(a)] += a
        peak = np.abs(mix).max()
        if peak > 1:  # turn the whole song down rather than clip
            mix /= peak
        ffmpeg(["-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", "-", "-c:a", "libopus",
                "-b:a", BITRATE, str(tmp)], mix.astype(np.float32).tobytes())
        tmp.rename(out)
        return "done", song_dir.name, ""
    except Exception as e:  # keep going with the remaining songs
        tmp.unlink(missing_ok=True)
        return "failed", song_dir.name, str(e)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--limit", type=int, help="only the first N songs (for a test)")
    p.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = p.parse_args()

    songs = sorted(d for d in STEMS_DIR.iterdir() if d.is_dir())[: a.limit]
    OUT_DIR.mkdir(exist_ok=True)
    count = dict.fromkeys(("done", "skipped", "empty", "failed"), 0)
    with Pool(a.jobs) as pool:
        for i, (status, name, msg) in enumerate(pool.imap_unordered(mix_song, songs), 1):
            count[status] += 1
            if msg:
                print(f"{status.upper()}: {name}: {msg}", flush=True)
            if i % 250 == 0:
                print(f"{i}/{len(songs)}", flush=True)
    print(count)


if __name__ == "__main__":
    main()
