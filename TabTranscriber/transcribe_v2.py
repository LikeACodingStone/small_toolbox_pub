#!/usr/bin/env python3
"""guitar.wav -> MIDI + Guitar Pro (.gp5) draft.

Pipeline: Basic Pitch (ONNX) -> tempo/beat grid (librosa) -> 16th-note quantize
-> string/fret assignment (Viterbi, minimises hand movement) -> PyGuitarPro.
Assumes constant tempo and 4/4. Output is a DRAFT: fix by ear afterwards.
v2: fractional tempo from audio onsets (Rayleigh), per-measure integer tempos track it in the .gp5, cp1252-safe text, <name>.mid.
"""
import argparse
import itertools
import json
import logging
import os
import re
import sys
import unicodedata
from pathlib import Path

DATA = Path(os.environ.get("SONGTOTAB_DATA", Path(__file__).resolve().parent.parent / "SongToTabData"))  # generated files live outside the project

logging.disable(logging.WARNING)
import guitarpro as gp
import librosa
import numpy as np
from basic_pitch import ICASSP_2022_MODEL_PATH
from basic_pitch.inference import predict

TUNING = [64, 59, 55, 50, 45, 40]  # string 1..6 (high E .. low E)
MAX_FRET = 17
SLOTS_PER_MEASURE = 16            # 4/4 in 16ths

def detect_tempo(path, bpm_override):
    y, sr = librosa.load(path, sr=22050, mono=True)
    if bpm_override:
        bpm = float(bpm_override)
        _, beats = librosa.beat.beat_track(y=y, sr=sr, bpm=bpm, units="time")
    else:
        tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
        bpm = float(np.atleast_1d(tempo)[0])
        while bpm < 70:
            bpm *= 2
        while bpm > 160:
            bpm /= 2
    return bpm, beats


def pick_offset(beats, bpm):
    """Time of beat 0: median phase of detected beats on the constant grid."""
    if len(beats) == 0:
        return 0.0
    period = 60.0 / bpm
    phase = np.median((beats % period))
    return float(phase)


MIN_S = 15.0           # Rayleigh statistic below this = tempo not supported by onsets
SEARCH = 0.07          # tempo scan range: bpm0*(1-SEARCH) .. bpm0*(1+SEARCH)
COARSE_STEP = 0.025    # BPM step of the coarse fractional scan
FINE_STEP = 0.005      # BPM step of the refinement around the coarse peak


def audio_onsets(path):
    """Audio onset times (s) of `path` (one per detected event, not merged) and its duration."""
    y, sr = librosa.load(path, sr=22050, mono=True)
    t = librosa.onset.onset_detect(y=y, sr=sr, hop_length=128, units="time", backtrack=False)
    return np.asarray(t, dtype=float), float(len(y) / sr)


def rayleigh(onsets, bpm):
    """Rayleigh statistic of onsets against a 16th grid at `bpm` (float):
    S = |sum exp(2j*pi*t/sixteenth)|^2 / N (unweighted; ~1 for random onsets, large
    when onsets cluster at one phase). Returns (S, phase_in_seconds_within_a_16th)."""
    if len(onsets) == 0:
        return 0.0, 0.0
    sixteenth = 60.0 / bpm / 4
    z = np.sum(np.exp(2j * np.pi * onsets / sixteenth))
    s = float(abs(z) ** 2 / len(onsets))
    t0_16 = float((np.angle(z) / (2 * np.pi)) * sixteenth % sixteenth)
    return s, t0_16


def scan_tempo(onsets, bpm0):
    """Fractional scan of [bpm0*0.93, bpm0*1.07] in COARSE_STEP BPM, then FINE_STEP
    refinement of the best peak (+-COARSE_STEP). Returns (best_bpm float, best_S)."""
    grid = np.arange(bpm0 * (1 - SEARCH), bpm0 * (1 + SEARCH) + 1e-9, COARSE_STEP)
    ss = np.array([rayleigh(onsets, b)[0] for b in grid])
    c = float(grid[int(np.argmax(ss))])
    fine = np.arange(c - COARSE_STEP, c + COARSE_STEP + 1e-9, FINE_STEP)
    fs = np.array([rayleigh(onsets, b)[0] for b in fine])
    i = int(np.argmax(fs))
    return float(fine[i]), float(fs[i])


def offset_for(onsets, bpm, beat_offset):
    """Beat-0 time for tempo `bpm`: grid phase t0_16 from the onsets, then
    t0_16 + k*sixteenth (k=0..3) nearest the tracker offset, circular modulo one beat."""
    beat = 60.0 / bpm
    sixteenth = beat / 4
    _, t0_16 = rayleigh(onsets, bpm)
    ref = beat_offset % beat
    def dist(t):
        d = abs(t - ref) % beat
        return min(d, beat - d)
    return float(min((t0_16 + k * sixteenth for k in range(4)), key=dist) % beat)


def choose_tempo(sources, bpm0, beat_offset, forced):
    """sources: ordered list of (name, onsets) to try (drums first, then guitar).
    Returns dict: bpm (float), offset, source ('drums'/'guitar'/'forced'/'fallback'),
    S (at chosen bpm), S_round (at round(bpm0)), tried {name: {best_bpm, S, S_round, S_bpm0}}.
    Fallback / forced = float tempo (bpm0 or --bpm) with the tracker offset, as in transcribe.py."""
    base = int(round(bpm0))
    tried = {}
    def stats(name, on, b_best, s_best):
        tried[name] = {"best_bpm": b_best, "S": s_best, "S_round": rayleigh(on, base)[0],
                       "S_bpm0": rayleigh(on, bpm0)[0]}
    if forced:
        name, on = sources[0]
        stats(name, on, bpm0, rayleigh(on, bpm0)[0])
        return dict(bpm=bpm0, offset=beat_offset, source="forced", S=tried[name]["S_bpm0"],
                    S_round=tried[name]["S_round"], tried=tried)
    for name, on in sources:
        b, s = scan_tempo(on, bpm0)
        stats(name, on, b, s)
        if s >= MIN_S:
            return dict(bpm=b, offset=offset_for(on, b, beat_offset), source=name,
                        S=s, S_round=tried[name]["S_round"], tried=tried)
    best = max(t["S"] for t in tried.values())
    print(f"WARNING: tempo not supported by note onsets (S={best:.1f}), using tracker tempo")
    first = next(iter(tried.values()))
    return dict(bpm=bpm0, offset=beat_offset, source="fallback", S=first["S_bpm0"],
                S_round=first["S_round"], tried=tried)


def dither_tempos(bpm, n_meas):
    """Integer per-measure tempos (floor or ceil of float `bpm`) so that the cumulative
    playback start of every measure stays closest to the float-tempo target i*240/bpm
    (greedy error feedback; ties keep the previous tempo to avoid needless changes).
    Returns (tempos, errors_s) where errors_s[i] = playback start - target for i=0..n_meas."""
    L = 240.0 / bpm
    lo, hi = int(np.floor(bpm)), int(np.ceil(bpm))
    cands = sorted({lo, hi})
    tempos, errs, play, prev = [], [0.0], 0.0, int(round(bpm))
    for j in range(n_meas):
        target = (j + 1) * L
        t = min(cands, key=lambda c: (round(abs(play + 240.0 / c - target), 9), c != prev))
        play += 240.0 / t
        tempos.append(t); errs.append(play - target); prev = t
    return tempos, errs


def gp_safe(text, fallback="Song"):
    """Text that pyguitarpro can write (cp1252). Unchanged if it encodes; else an
    ASCII transliteration (accents stripped) if that leaves letters/digits; else fallback."""
    try:
        text.encode("cp1252")
        return text
    except UnicodeEncodeError:
        pass
    ascii_ = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    ascii_ = re.sub(r"\s+", " ", ascii_).strip()
    return ascii_ if re.search(r"[A-Za-z0-9]", ascii_) else fallback


def candidates(pitch):
    out = []
    for s, open_p in enumerate(TUNING):
        fret = pitch - open_p
        if 0 <= fret <= MAX_FRET:
            out.append((s, fret))
    return out


def beat_options(pitches, limit=40):
    """All distinct-string assignments for a set of pitches, cheapest first."""
    per = [candidates(p) for p in pitches]
    if any(not c for c in per):
        pitches = [p for p, c in zip(pitches, per) if c]
        per = [c for c in per if c]
    if not pitches:
        return [], []
    opts = []
    for combo in itertools.product(*per):
        strings = [c[0] for c in combo]
        if len(set(strings)) != len(strings):
            continue
        frets = [c[1] for c in combo]
        fretted = [f for f in frets if f > 0]
        span = (max(fretted) - min(fretted)) if fretted else 0
        cost = (0 if span <= 4 else (span - 4) * 4) + sum(f * 0.05 for f in frets)
        opts.append((cost, list(combo)))
    opts.sort(key=lambda x: x[0])
    return pitches, opts[:limit]


def hand_pos(assign):
    fretted = [f for _, f in assign if f > 0]
    return float(np.mean(fretted)) if fretted else None


def viterbi(chords):
    """chords: list of pitch lists. Returns list of [(string, fret)]."""
    layers = []
    for pitches in chords:
        p, o = beat_options(pitches)
        layers.append((p, o))
    n = len(layers)
    best, back = [], []
    for i, (p, o) in enumerate(layers):
        if not o:
            best.append([]); back.append([]); continue
        costs, ptrs = [], []
        for c, a in o:
            if i == 0 or not best[i - 1]:
                costs.append(c); ptrs.append(-1); continue
            hp = hand_pos(a)
            bc, bj = 1e18, -1
            for j, (pc, pa) in enumerate(layers[i - 1][1]):
                php = hand_pos(pa)
                move = 0 if hp is None or php is None else abs(hp - php) * 0.7
                v = best[i - 1][j] + move
                if v < bc:
                    bc, bj = v, j
            costs.append(c + bc); ptrs.append(bj)
        best.append(costs); back.append(ptrs)
    result = [None] * n
    j = None
    for i in range(n - 1, -1, -1):
        p, o = layers[i]
        if not o:
            result[i] = ([], []); j = None; continue
        if j is None or j >= len(o) or (i < n - 1 and not best[i + 1]):
            j = int(np.argmin(best[i]))
        result[i] = (p, o[j][1])
        j = back[i][j]
    return result


def split_duration(slots):
    """slots (16ths) -> list of (value, dotted, slots) in standard note lengths."""
    table = [(16, 1, False), (12, 2, True), (8, 2, False), (6, 4, True),
             (4, 4, False), (3, 8, True), (2, 8, False), (1, 16, False)]
    out = []
    while slots > 0:
        for sl, val, dot in table:
            if sl <= slots:
                out.append((val, dot, sl)); slots -= sl; break
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("guitar", type=Path, help="guitar stem (wav)")
    ap.add_argument("--beats-from", type=Path, help="audio for tempo detection (e.g. drums.wav); default: the guitar file")
    ap.add_argument("-o", "--output", type=Path, help="output folder (default: <data>/tabs/<name>)")
    ap.add_argument("--bpm", type=float, help="force tempo")
    ap.add_argument("--onset", type=float, default=0.5)
    ap.add_argument("--frame", type=float, default=0.3)
    ap.add_argument("--min-note-ms", type=float, default=100)
    ap.add_argument("--max-voices", type=int, default=4, help="max simultaneous notes kept per beat")
    ap.add_argument("--title", default=None)
    a = ap.parse_args()

    name = a.guitar.parent.name if a.guitar.stem == "guitar" else a.guitar.stem
    out = a.output or DATA / "tabs" / name
    out.mkdir(parents=True, exist_ok=True)

    print("Transcribing audio -> notes (Basic Pitch) ...")
    _, midi, events = predict(str(a.guitar), ICASSP_2022_MODEL_PATH, onset_threshold=a.onset,
                              frame_threshold=a.frame, minimum_note_length=a.min_note_ms,
                              minimum_frequency=75, maximum_frequency=1400, multiple_pitch_bends=False)
    midi_path = out / f"{name}.mid"
    midi.write(str(midi_path))
    # (start_s, end_s, pitch, amplitude, bends)
    notes = [(float(s), float(e), int(p), float(amp)) for s, e, p, amp, _ in events
             if TUNING[-1] <= p <= TUNING[0] + MAX_FRET]
    print(f"  {len(notes)} notes")

    print("Detecting tempo ...")
    bpm0, beats = detect_tempo(str(a.beats_from or a.guitar), a.bpm)
    beat_offset = pick_offset(beats, bpm0)
    # tempo evidence = AUDIO onsets: the --beats-from audio first (drums), then the guitar stem
    beats_src = a.beats_from or a.guitar
    src_name = "guitar" if beats_src == a.guitar else ("drums" if beats_src.stem == "drums" else "beats-from")
    on, duration = audio_onsets(str(beats_src))
    sources = [(src_name, on)]
    if not a.bpm and beats_src != a.guitar:
        # lazy: guitar onsets are only needed if the first source is unsupported
        if scan_tempo(on, bpm0)[1] < MIN_S:
            sources.append(("guitar", audio_onsets(str(a.guitar))[0]))
    r = choose_tempo(sources, bpm0, beat_offset, bool(a.bpm))
    bpm, t0 = r["bpm"], r["offset"]     # bpm is a FLOAT: quantising grid and (via per-measure dithering) playback
    sixteenth = 60.0 / bpm / 4
    mode = "forced" if a.bpm else ("refined" if r["source"] in ("drums", "guitar", "beats-from") else "tracker-fallback")
    tried = "; ".join(f"{n}: best {t['best_bpm']:.3f} S={t['S']:.1f} S@bpm0={t['S_bpm0']:.1f}"
                      for n, t in r["tried"].items())
    print(f"  tracker bpm0={bpm0:.2f} -> BPM {bpm:.3f} ({mode}, source={r['source']}), S={r['S']:.1f}, "
          f"S@round(bpm0)={r['S_round']:.1f}, offset {t0:.3f}s (tracker offset {beat_offset:.3f}s)")
    print(f"  onset sources tried -> {tried}")

    # quantise onsets to 16th slots; merge notes in the same slot
    slots = {}
    for s, e, p, amp in notes:
        k = int(round((s - t0) / sixteenth))
        if k < 0:
            continue
        end = max(k + 1, int(round((e - t0) / sixteenth)))
        slots.setdefault(k, {})
        if p not in slots[k] or slots[k][p][1] < amp:
            slots[k][p] = (end, amp)
    starts = sorted(slots)
    if not starts:
        sys.exit("No notes found")
    last_end = max(v[0] for d in slots.values() for v in d.values())
    n_meas = (last_end + SLOTS_PER_MEASURE - 1) // SLOTS_PER_MEASURE + 1

    # per onset: strongest notes, length until next onset
    chords, info = [], []
    for i, k in enumerate(starts):
        d = sorted(slots[k].items(), key=lambda kv: -kv[1][1])[:a.max_voices]
        pitches = sorted(p for p, _ in d)
        nxt = starts[i + 1] if i + 1 < len(starts) else k + 16
        held = max(v[0] for _, v in d)
        length = max(1, min(nxt, max(held, k + 1)) - k)
        chords.append(pitches)
        info.append((k, length))
    print("Assigning strings/frets ...")
    assign = viterbi(chords)

    song = gp.models.Song()
    song.title = gp_safe(a.title or name)
    song.tempo = int(round(bpm))      # header tempo; per-measure changes below follow the float tempo
    tr = song.tracks[0]
    tr.name = gp_safe("Guitar (draft)", "Guitar")
    tr.channel.instrument = 25  # steel acoustic
    # build measures
    song.measureHeaders = []
    tr.measures = []
    start = 960
    for m in range(n_meas):
        h = gp.models.MeasureHeader(number=m + 1, start=start)
        h.timeSignature.numerator = 4
        h.timeSignature.denominator.value = 4
        song.measureHeaders.append(h)
        tr.measures.append(gp.models.Measure(tr, h))
        start += h.length

    def add_beat(meas, slot_in_measure, slots_len, notes_assign):
        voice = meas.voices[0]
        pos = slot_in_measure
        for val, dot, sl in split_duration(slots_len):
            b = gp.models.Beat(voice)
            b.start = meas.header.start + pos * (gp.models.Duration.quarterTime // 4)
            b.duration = gp.models.Duration(value=val, isDotted=dot)
            if notes_assign:
                b.status = gp.models.BeatStatus.normal
                for (s, f), p in notes_assign:
                    n = gp.models.Note(b)
                    n.string, n.value, n.velocity = s + 1, f, 95
                    n.type = gp.models.NoteType.normal
                    b.notes.append(n)
                notes_assign = None   # later pieces of a split beat become ties -> rests for simplicity
            else:
                b.status = gp.models.BeatStatus.rest
            voice.beats.append(b)
            pos += sl

    cursor = 0
    for (k, length), (pitches, ass) in zip(info, assign):
        if not ass:
            continue
        if k < cursor:
            continue
        # rest up to k
        while cursor < k:
            m = cursor // SLOTS_PER_MEASURE
            room = (m + 1) * SLOTS_PER_MEASURE - cursor
            run = min(room, k - cursor)
            add_beat(tr.measures[m], cursor % SLOTS_PER_MEASURE, run, None)
            cursor += run
        remaining, first = length, True
        while remaining > 0:
            m = k // SLOTS_PER_MEASURE if first else cursor // SLOTS_PER_MEASURE
            room = (m + 1) * SLOTS_PER_MEASURE - cursor
            run = min(room, remaining)
            add_beat(tr.measures[m], cursor % SLOTS_PER_MEASURE, run,
                     list(zip(ass, pitches)) if first else None)
            cursor += run; remaining -= run; first = False
    # pad last measure with rests, and empty measures
    for m, meas in enumerate(tr.measures):
        filled = sum(b.duration.time for b in meas.voices[0].beats)
        missing = (meas.header.length - filled) // (gp.models.Duration.quarterTime // 4)
        pos = SLOTS_PER_MEASURE - missing
        if missing > 0:
            add_beat(meas, pos, missing, None)
    # per-measure integer tempos that track the float tempo (tempo change on the first beat of a measure)
    tempos, errs = dither_tempos(bpm, len(tr.measures))
    n_changes, prev_t = 0, song.tempo
    for meas, t in zip(tr.measures, tempos):
        if t != prev_t:
            first_beat = meas.voices[0].beats[0]
            assert first_beat.start == meas.header.start
            first_beat.effect.mixTableChange = gp.models.MixTableChange(
                tempo=gp.models.MixTableItem(value=t, duration=0), tempoName="", hideTempo=True)
            n_changes += 1
        prev_t = t
    assert all(20 <= t <= 300 for t in tempos), "tempo outside Guitar Pro range"
    max_err_ms = max(abs(e) for e in errs) * 1000
    print(f"  GP tempo: header {song.tempo}, {n_changes} tempo changes over {len(tempos)} measures "
          f"(range {min(tempos)}-{max(tempos)}), max timing error {max_err_ms:.1f} ms")
    (out / "tempo.json").write_text(json.dumps({
        "tracker_bpm0": bpm0, "bpm": bpm, "bpm_float": bpm, "bpm_header": song.tempo,
        "mode": mode, "source": r["source"], "S": r["S"],
        "S_at_round_bpm0": r["S_round"], "round_bpm0": int(round(bpm0)),
        "offset_s": t0, "tracker_offset_s": beat_offset, "duration_s": duration,
        "n_measures": len(tempos), "n_tempo_changes": n_changes,
        "max_timing_error_ms": max_err_ms,
        "sources_tried": r["tried"], "min_S": MIN_S}, indent=2) + "\n")
    path = out / f"{name}.gp5"
    tmp = path.with_name(path.name + ".tmp")
    try:
        gp.write(song, str(tmp), version=(5, 1, 0))
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    print(f"Wrote {path}\nWrote {midi_path}\nWrote {out / 'tempo.json'}")


if __name__ == "__main__":
    main()
