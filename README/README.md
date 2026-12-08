# QMediaPlayer

Windows and Linux music player for sorting songs into genre folders. All application messages and tooltips are in English.

## Windows

Install Python 3.10 or newer (3.12 recommended), then run:

```bat
py -3 -m pip install -r requirements.txt
py -3 player.py
```

After installing dependencies, double-click `run_player.bat` to start.

## Linux

From a graphical desktop terminal:

```bash
bash run_player.sh
```

The launcher creates `.venv-linux` and installs dependencies on first launch. Later launches reuse the environment; changes to `requirements.txt` trigger dependency installation. You can invoke the script by absolute path from another directory. To select a Python version:

```bash
QMEDIA_PYTHON=python3.12 bash run_player.sh
```

Ubuntu/Debian prerequisites, if missing:

```bash
sudo apt install python3 python3-venv
```

If Qt reports missing xcb libraries:

```bash
sudo apt install libxcb-xinerama0 libxcb-cursor0 libxkbcommon-x11-0 libegl1
```

A graphical session and audio output are required. For xrdp, the system must provide an active remote audio sink. The player repairs a missing `XDG_RUNTIME_DIR` when the current user's runtime directory exists, but does not install or load system audio modules.

## Controls

- **Folder path** (bottom row): click it to choose a source folder. Subfolders are scanned, excluding `tmp_trash`, `classify`, the chosen classify folder, hidden audio files and symbolic links. The player remembers the folder and track, and starts the track from the beginning next time.
- **⌄** (beside the path) lists the five most recently opened folders; pick one to reopen it, or choose another folder.
- **CLASSIFY** (folder icon) chooses the folder that receives the genre subfolders. The path is stored but not displayed (hover to see it); click again to change it. Until one is chosen the button reads **SET CLASSIFY** (amber), and clicking a genre asks for the folder first.
- **Genre buttons** immediately move the current file to `<classify>/<genre>/`. Playback continues uninterrupted to the end, then advances. Paused tracks remain paused. Repeated classification is ignored. Playback uses a private temporary file so Windows does not lock the original; this requires temporary disk space for one audio file.
- **Move scope** (person / people icon): *one person* moves only the current song; *two people* (default) also moves every other track by the same singer (file name text before ` - `; names without it move alone).
- **VOL- / VOL+** change player volume by 10 percentage points.
- **Previous / Play-Pause / Next** control playback. Random-mode Previous follows navigation history.
- **Sequential / random** (repeat / red shuffle icon) is one toggle. Sequential playback loops. Random playback shuffles using a timestamp seed, avoids repeats within each round, and avoids repeating the last track at the start of the next round when possible. The random queue is persisted across restarts.
- **Eye** switches layouts. Open eye: full layout with genres. Crossed eye: compact layout with playback controls, RESTORE / RESTORE MOVE, a lyrics panel and the status line. The lyrics scroll with playback. Timed `.lrc` lines highlight and stay centred; untimed lyrics scroll in proportion to the position. Scrolling the panel by hand pauses auto-scroll for a few seconds. Lyrics come from `Song.lrc` / `Song.txt` beside the song (UTF-8, UTF-16 or GBK), else from lyrics embedded in the file (MP3 USLT, FLAC/OGG/Opus `LYRICS`, M4A `©lyr`).
- **DEL** moves the current unclassified track into `<source>/tmp_trash` without confirmation, then advances. The file name is appended to `<classify>/cache/YYYY-MM.txt` (one file per month, created automatically; each line is `date time<TAB>file name`). Without a classify folder the deletion is not listed.
- **RESTORE MOVE** moves the files of the latest genre click (one song or the whole singer's batch) back to where they came from, without interrupting playback. Click again to undo earlier clicks; the last 20 batches per source folder survive restarts.
- **RESTORE** restores the most recently deleted track to its original location without interrupting playback. Each source folder independently retains up to 10 deleted tracks. Deleting an 11th permanently removes the oldest retained track without confirmation. Restore records survive restarts.
- **X** closes the player. Drag the blue background to move the window.

Moves and restores add a numeric suffix if the destination exists; existing files are never overwritten. Classified tracks leave the pending list immediately; the counter can show `0/N` while that track finishes.

Text fields are single lines centred vertically in their boxes. The track name and status line first tighten letter spacing slightly (never below 95 %, so letters never touch), then shrink to 8 pt, then end with an ellipsis. Long folder paths omit leading components. Hover to see full text. The status line (bottom row; under the lyrics in compact mode) shows the most recent brief message; hover to view error details. The clock shows elapsed / total time.

The window scales by the exact display factor (for example 125 % on Windows), so text and boxes grow together.

## Storage and formats

Settings and restore records use SQLite:

- Windows: `%LOCALAPPDATA%\QMediaClassifier\player.db`
- Linux: `$XDG_DATA_HOME/QMediaClassifier/player.db`, defaulting to `~/.local/share/QMediaClassifier/player.db`.

Audio uses pygame/SDL_mixer. MP3, WAV, OGG, Opus (`.opus`) and FLAC are supported by common builds. M4A, AAC and WMA decoding depends on the installed SDL_mixer build. Undecodable files are skipped without deleting them; playback stops if none can be decoded.

## Project files

- `player.py`: UI, playback and application entry point.
- `library.py`: scanning, database, shuffle queue, recent folders and file operations (classify, move-back, delete list).
- `lyrics.py`: sidecar and embedded lyrics, LRC parsing.
- `Icons/`: the 25 PNGs used by buttons, including both states of each toggle. DEL, RESTORE, RESTORE MOVE and CLASSIFY are text drawn by Qt, so they follow system scaling.
- `tools/generate_icons.py`: rebuilds high-resolution button artwork with Qt (`QT_QPA_PLATFORM=offscreen python tools/generate_icons.py`); no extra dependency.
- `design/`: SVG drawings of the layout (`qmediaplayer-proposed.svg` is the implemented one; `qmediaplayer-review.svg` lists the fixed issues) and their generator `draw_ui_svg.py`.
- `tests/`: temporary-file and offscreen playback tests, including a check that no controls overlap and every button label fits.
- `run_player.sh` / `run_player.bat`: Linux / Windows launchers.
- `QMediaPlayer.spec`: Windows PyInstaller configuration.

## Tests

```bash
.venv-linux/bin/python -m unittest discover -s tests -v
```

On Windows:

```bat
py -3 -m unittest discover -s tests -v
```

Tests use temporary directories, generated WAV files and dummy audio, without accessing your music library.

## Windows executable

Build on Windows:

```bat
py -3 -m pip install pyinstaller
py -3 -m PyInstaller --clean QMediaPlayer.spec
```

Output: `dist\QMediaPlayer.exe`. Icons are bundled; the database remains in the user data directory.
