# SongSeparator

Point it at a folder of songs. It splits each song into separate stems:
`drums`, `guitar`, `piano`, `bass`, `vocals`, `other`.

It uses Demucs `htdemucs_6s`. This is why guitar and piano come out separately.
The `htdemucs_ft` model used in the ComfyUI `Music_*` workflows has only 4 stems
(drums, bass, vocals, other), so guitar and piano stay merged in "other".

## Setup (once)
```bash
./setup.sh      # creates ../SongToTabData/venvs/SongSeparator with ROCm PyTorch + demucs
```

## Use
```bash
./run.sh /path/to/songs                       # all stems
./run.sh /path/to/songs --stems drums,guitar  # only these
./run.sh                                      # uses ./input
```
Output: `../SongToTabData/stems/<song name>/drums.opus`, `guitar.opus`, ... (see `config.toml`)

Options: `--format flac`, `--recursive`, `--overwrite`, `--shifts 2` (better, slower),
`-o <output dir>`, `--device cpu`. Songs that already have output are skipped.

## Notes
- The first run downloads the model weights (about 55 MB) to `~/.cache/torch`.
- The guitar stem from the 6-stem model is the weakest one. It can leak other
  instruments, especially on dense mixes. The piano stem is also modest.
- Next step: feed `guitar.wav` (and `drums.wav` for beat detection) into the
  audio-to-MIDI / Guitar Pro stage. 
  for the environment.
