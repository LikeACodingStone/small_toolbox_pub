#!/usr/bin/env python3
"""guitar.wav -> MIDI + Guitar Pro (.gp5) draft.

Pipeline: Basic Pitch (ONNX) -> tempo/beat grid (librosa) -> 16th-note quantize
-> string/fret assignment (Viterbi, minimises hand movement) -> PyGuitarPro.
Assumes constant tempo and 4/4. Output is a DRAFT: fix by ear afterwards.
"""
import argparse
import os
import itertools
import logging
import sys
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
    ap.add_argument("-o", "--output", type=Path, help="output folder (default: <data>/tabs_v1/<name>)")
    ap.add_argument("--bpm", type=float, help="force tempo")
    ap.add_argument("--onset", type=float, default=0.5)
    ap.add_argument("--frame", type=float, default=0.3)
    ap.add_argument("--min-note-ms", type=float, default=100)
    ap.add_argument("--max-voices", type=int, default=4, help="max simultaneous notes kept per beat")
    ap.add_argument("--title", default=None)
    a = ap.parse_args()

    name = a.guitar.parent.name if a.guitar.stem == "guitar" else a.guitar.stem
    out = a.output or DATA / "tabs_v1" / name
    out.mkdir(parents=True, exist_ok=True)

    print("Transcribing audio -> notes (Basic Pitch) ...")
    _, midi, events = predict(str(a.guitar), ICASSP_2022_MODEL_PATH, onset_threshold=a.onset,
                              frame_threshold=a.frame, minimum_note_length=a.min_note_ms,
                              minimum_frequency=75, maximum_frequency=1400, multiple_pitch_bends=False)
    midi.write(str(out / "guitar.mid"))
    # (start_s, end_s, pitch, amplitude, bends)
    notes = [(float(s), float(e), int(p), float(amp)) for s, e, p, amp, _ in events
             if TUNING[-1] <= p <= TUNING[0] + MAX_FRET]
    print(f"  {len(notes)} notes")

    print("Detecting tempo ...")
    bpm, beats = detect_tempo(str(a.beats_from or a.guitar), a.bpm)
    t0 = pick_offset(beats, bpm)
    sixteenth = 60.0 / bpm / 4
    print(f"  BPM {bpm:.1f}, beat offset {t0:.3f}s")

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
    song.title = a.title or name
    song.tempo = int(round(bpm))
    tr = song.tracks[0]
    tr.name = "Guitar (draft)"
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
    path = out / f"{name}.gp5"
    gp.write(song, str(path), version=(5, 1, 0))
    print(f"Wrote {path}\nWrote {out / 'guitar.mid'}")


if __name__ == "__main__":
    main()
