# SongToTab

Song audio -> separated stems -> guitar tab draft. One folder, one entry point: `./tab`.

```
SongToTab/              the project: code and config only
  tab                 entry point (status / separate / transcribe / no-guitar)
  SongSeparator/      Demucs htdemucs_6s: song -> drums, bass, vocals, guitar, piano, other (24 kHz Opus)
    config.toml         songs folder, output folder, stems, bitrate, device  <- the one file you edit
  TabTranscriber/     guitar stem -> MIDI + Guitar Pro draft
    transcribe_v2.py    current version (fractional tempo, per-measure tempo, safe text)
    transcribe.py       v1, kept for reference

SongToTabData/          everything generated (inside this folder, git-ignored)
  stems/<song>/*.opus     separator output
  no_guitar/<song>.opus   backing tracks without guitar
  tabs/<song>/            <song>.mid, <song>.gp5, tempo.json, log.txt  (v2)
  tabs_v1/<song>/         older v1 drafts
  venvs/                  SongSeparator and TabTranscriber virtual environments
  input/  logs/
```
Location is `SongToTabData` inside this folder (git-ignored); override with the `SONGTOTAB_DATA` environment variable.

## Launcher
`./run_linux.sh setup` builds both venvs once; `./run_linux.sh <command>` is the same as `./tab <command>` but checks the venvs first.

## Daily use
```bash
./tab status                       # what is done, what is waiting
./tab separate                     # split the songs folder named in config.toml
./tab separate /other/folder       # or a different folder
./tab transcribe "Patience"        # one song (part of the name is enough)
./tab transcribe --all             # every separated song without a tab yet
./tab no-guitar                    # backing tracks without guitar
```
Finished songs are skipped; nothing is overwritten.

## Rules of the pipeline
- Separation first; a song can be transcribed only after its stems exist. Songs are independent of each other.
- The tab is an **unchecked draft**: constant tempo, 4/4, 16th grid, no techniques. Nobody has listened to it.
- Each project has its own venv in `SongToTabData/venvs/`, not shared with ComfyUI. Both are rebuildable: `SongSeparator/setup.sh` and `TabTranscriber/setup.sh`.
- The venvs contain absolute paths: if `SongToTabData` is moved, `sed` the old path in `venvs/*/bin` and fix `config.toml` .

## Outside this folder (on purpose)
- Your song library is read from `input.dir` in `SongSeparator/config.toml` (default `SongToTabData/input`).
- Nothing else: `CLAUDE.md` and `.claude/agents/` (the manager instructions and the separator / transcriber / reviewer workers) are in this folder. Start Claude from here.
