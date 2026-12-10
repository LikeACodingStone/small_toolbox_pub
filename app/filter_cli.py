"""Music Filter without a window: ``python main.py filter -i IN -o OUT [options]``."""

from __future__ import annotations

import argparse
import threading
from pathlib import Path


def main(argv: list[str]) -> int:
    from . import filter_engine as engine

    parser = argparse.ArgumentParser(
        prog="main.py filter",
        description="Move/convert every audio file in INPUT into OUTPUT as 48 kHz Opus with tags.",
    )
    parser.add_argument("-i", "--input", required=True, type=Path, help="input folder")
    parser.add_argument("-o", "--output", required=True, type=Path, help="output folder")
    parser.add_argument("-j", "--jobs", type=int, default=4, help="parallel files (default 4)")
    parser.add_argument("--on-exists", choices=["skip", "keep-both", "overwrite"], default="skip",
                        help="when the output file already exists (default skip)")
    parser.add_argument("--no-online", dest="online", action="store_false",
                        help="don't look up missing lyrics/covers with music-autotag")
    parser.add_argument("--verify", action="store_true",
                        help="music-autotag also checks existing lyrics/tags (slower)")
    parser.add_argument("--helpers", type=Path,
                        help="MusicHandleCode folder (music-autotag, ncm2music.py)")
    parser.add_argument("-n", "--dry-run", action="store_true", help="preview only, change nothing")
    args = parser.parse_args(argv)

    if args.helpers:
        engine.set_handle_dir(args.helpers)

    def emit(kind, **kw):
        if kind == "log":
            print(kw["text"], flush=True)

    settings = engine.Settings(
        input_dir=args.input, output_dir=args.output, workers=args.jobs,
        on_exists=args.on_exists, online_tags=args.online, verify=args.verify,
        dry_run=args.dry_run,
    )
    stop = threading.Event()
    try:
        counts = engine.Converter(settings, emit, stop).run()
    except KeyboardInterrupt:
        stop.set()
        return 130
    except Exception as exc:
        print(f"error: {exc}")
        return 2
    return 1 if counts.get("error") else 0
