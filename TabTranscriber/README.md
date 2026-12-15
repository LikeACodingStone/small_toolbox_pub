# TabTranscriber
guitar.wav (from ../SongSeparator) -> `<song>.mid` + `<song>.gp5` (Guitar Pro draft).

## Setup (once)
```bash
./setup.sh      # creates ../SongToTabData/venvs/TabTranscriber (basic-pitch is installed with --no-deps, no TensorFlow)
```

## Use
```bash
source ../SongToTabData/venvs/TabTranscriber/bin/activate
python transcribe_v2.py ../SongToTabData/stems/<song>/guitar.opus \
       --beats-from ../SongToTabData/stems/<song>/drums.opus
```
Options: `--bpm`, `--onset`, `--frame`, `--min-note-ms`, `--max-voices`.

Limits: constant tempo, 4/4, 16th-note grid (triplet/6-8 feel is not represented),
no bends/slides/techniques. Always check against the recording.
