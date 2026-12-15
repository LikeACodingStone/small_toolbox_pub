#!/usr/bin/env python3
"""Split every song in a folder into stems (drums, guitar, piano, bass, vocals, other).

Settings come from config.toml (next to this script); command-line options override it.
Uses Demucs htdemucs_6s, which splits guitar and piano into separate stems.
Output: <output.dir>/<song>/<stem>.opus
"""
import argparse
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import torch
import torchaudio.functional as AF
from demucs.apply import apply_model
from demucs.audio import AudioFile
from demucs.pretrained import get_model

HERE = Path(__file__).parent
DATA = Path(os.environ.get("SONGTOTAB_DATA", Path(__file__).resolve().parent.parent / "SongToTabData"))  # generated files live outside the project
AUDIO_EXT = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".opus", ".aac", ".wma"}
OPUS_RATES = {8000, 12000, 16000, 24000, 48000}


def write_opus(path, audio, rate, bitrate):
    """audio: float tensor (channels, samples) already at `rate`."""
    data = audio.clamp(-1, 1).T.contiguous().cpu().numpy().astype("float32").tobytes()
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(rate),
           "-ac", str(audio.shape[0]), "-i", "-", "-c:a", "libopus", "-b:a", bitrate,
           "-application", "audio", str(path)]
    r = subprocess.run(cmd, input=data, capture_output=True)
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors="replace"))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input", type=Path, nargs="?", help="songs folder or file (default: input.dir in config)")
    p.add_argument("-c", "--config", type=Path, default=HERE / "config.toml")
    p.add_argument("-o", "--output", type=Path)
    p.add_argument("--stems")
    p.add_argument("--sample-rate", type=int)
    p.add_argument("--bitrate")
    p.add_argument("--model")
    p.add_argument("--shifts", type=int)
    p.add_argument("--device")
    p.add_argument("--recursive", action="store_true", default=None)
    p.add_argument("--overwrite", action="store_true", default=None)
    a = p.parse_args()

    cfg = {}
    if a.config.exists():
        cfg = tomllib.loads(a.config.read_text())
    inp, out, mod = cfg.get("input", {}), cfg.get("output", {}), cfg.get("model", {})

    src = a.input or Path(inp.get("dir", DATA / "input"))
    out_root = a.output or Path(out.get("dir", DATA / "stems"))
    stems = a.stems or out.get("stems", "all")
    rate = a.sample_rate or out.get("sample_rate", 24000)
    bitrate = a.bitrate or out.get("bitrate", "96k")
    model_name = a.model or mod.get("name", "htdemucs_6s")
    shifts = a.shifts if a.shifts is not None else mod.get("shifts", 1)
    device = a.device or mod.get("device", "auto")
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    recursive = a.recursive if a.recursive is not None else inp.get("recursive", False)
    overwrite = a.overwrite if a.overwrite is not None else out.get("overwrite", False)
    if out.get("format", "opus") != "opus":
        sys.exit("Only format = \"opus\" is supported.")
    if rate not in OPUS_RATES:
        sys.exit(f"Opus sample_rate must be one of {sorted(OPUS_RATES)}, got {rate}")

    if src.is_file():
        files = [src]
    elif src.is_dir():
        it = src.rglob("*") if recursive else src.glob("*")
        files = sorted(f for f in it if f.is_file() and f.suffix.lower() in AUDIO_EXT)
    else:
        sys.exit(f"Input not found: {src}")
    if not files:
        sys.exit(f"No audio files found in {src}")

    print(f"Config: {a.config}\nInput: {src}  Output: {out_root}  Opus {rate} Hz {bitrate}")
    print(f"Loading {model_name} on {device} ...")
    model = get_model(model_name)
    model.eval()
    model.to(device)
    wanted = model.sources if stems == "all" else [s.strip() for s in stems.split(",")]
    bad = [s for s in wanted if s not in model.sources]
    if bad:
        sys.exit(f"Unknown stem(s) {bad}; model provides {model.sources}")

    for i, f in enumerate(files, 1):
        out_dir = out_root / f.stem
        if not overwrite and all((out_dir / f"{s}.opus").exists() for s in wanted):
            print(f"[{i}/{len(files)}] skip (done): {f.name}")
            continue
        print(f"[{i}/{len(files)}] {f.name}")
        try:
            wav = AudioFile(f).read(streams=0, samplerate=model.samplerate, channels=model.audio_channels)
            ref = wav.mean(0)
            wav = (wav - ref.mean()) / ref.std()
            with torch.no_grad():
                sources = apply_model(model, wav[None], device=device, shifts=shifts,
                                      split=True, overlap=0.25, progress=True)[0]
            sources = sources * ref.std() + ref.mean()
            out_dir.mkdir(parents=True, exist_ok=True)
            for name, s in zip(model.sources, sources):
                if name in wanted:
                    s = AF.resample(s.cpu(), model.samplerate, rate)
                    write_opus(out_dir / f"{name}.opus", s, rate, bitrate)
            print(f"    -> {out_dir}")
        except Exception as e:  # keep going with the remaining songs
            print(f"    FAILED: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
