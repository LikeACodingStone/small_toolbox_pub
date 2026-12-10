# Music Resampler Qt

PyQt5 desktop tool for music folders, with two pages (tabs at the top; `Ctrl+1` / `Ctrl+2`):

- **Music Filter**: move/convert every audio file of an input folder into an output library
  as 48 kHz Opus with tags, lyrics and covers, logging every change (merged from the
  standalone MusicFilter project).
- **Opus Resampler**: scan a folder, inspect sample rates, convert audio to Opus (or resample
  Opus downward), and safely delete original FLAC/MP3 files once matching Opus outputs exist.

# Opus Resampler page

## Features

- Opens any folder and recursively scans audio files.
- Supports `.mp3` and `.flac` inputs. If no MP3/FLAC sources are found, `.opus` files are scanned for downward resampling.
- Uses `ffprobe` to detect original sample rate and bitrate.
- Generates an original sample-rate list in the UI table.
- Converts to Opus with `ffmpeg`.
- Resamples Opus-only folders downward into a sibling folder named with `_rsm`; originals are never deleted or overwritten.
- Automatic target sample-rate mapping based on the previous script:
  - `<= 8 kHz -> 8000 Hz`
  - `<= 12 kHz -> 12000 Hz`
  - `<= 16 kHz -> 16000 Hz`
  - `<= 24 kHz -> 24000 Hz`
  - higher rates -> `48000 Hz`
- Manual max sample-rate selection: `8000`, `12000`, `16000`, `24000`, `48000`. This is an upper limit, not a forced output rate.
- Downsampling also caps Opus bitrate by the target sample rate, so low-rate outputs do not keep oversized source/default bitrates.
- Multi-core scanning and conversion with adjustable worker count. FFmpeg runs at lowered priority and uses up to (CPU cores - 1) workers, so the UI stays responsive while converting.
- `Cancel` stops a running scan, conversion, or delete within a moment; running `ffmpeg`/`ffprobe` processes are killed. Closing the window while a task runs offers to cancel it.
- Never hangs on a bad file: `ffmpeg`/`ffprobe` run without terminal input (`-nostdin`) and are stopped after a timeout (60 s per probe, 30 min per conversion).
- Conversions write to a temporary `<name>.opus.part` file and are renamed to `.opus` only on success, so a failed or cancelled conversion never leaves a truncated `.opus` that the delete step would trust.
- The file table handles very large folders (tens of thousands of files) without freezing. Columns are fitted to the window width (no sideways scrolling); long File, Output and Message values are shortened with "..." and shown in full on hover. Dragging a column edge keeps your widths until the next scan; drag the table/log divider to resize the log.
- Conversion messages include source and output file sizes for quick log inspection.
- Cross-platform support for Windows, Linux, and macOS.
- Independent safe delete function:
  - scans the current table data,
  - checks whether same-name `.opus` exists,
  - deletes only `.flac` and `.mp3`,
  - never deletes source files without a matching Opus output.

## Workflow

1. On the **Opus Resampler** tab, click `Open Folder`.
2. The app scans recursively and fills the table.
3. Choose `Auto mapping` or a max sample-rate limit.
4. Adjust `Workers` if needed. The default is based on CPU core count.
5. Click `Convert to Opus`. For Opus-only folders, choose a lower max sample rate and click `Resample Opus`.
6. After conversion, click `Delete FLAC/MP3 with Opus` if you want to remove original source files.

## Output Rules

- `.mp3 -> .opus`
- `.flac -> .opus`
- `.opus -> ../<selected-folder>_rsm/<same-relative-path>.opus` only when the folder has no MP3/FLAC sources.
- Generated `.resampled.opus` files and nested `_rsm` output folders are skipped during Opus-only scans.

By default, existing Opus outputs are not overwritten. Enable `Overwrite existing opus` to replace them.

# Music Filter page

Pick an **input** folder and an **output** folder. Every audio file in the input folder
(searched recursively) ends up in the output folder as a **48 kHz Opus** file with its tags,
in the same sub-folder layout. Originals are not kept, and every change is logged.

| Input file | What happens |
|---|---|
| Opus in Ogg (`.opus`, `.ogg`): already done | **moved** as is, no re-encoding |
| Opus in another container (`.webm`, `.mka`, ...) | **remuxed** to `.opus`, no re-encoding |
| NetEase `.ncm` | decrypted with `ncm2music.py` (Helpers folder), then converted |
| Any other audio (mp3, flac, wav, m4a, aac, wma, ape, wv, aiff, dsf, ogg vorbis, ...) | **converted** with ffmpeg/libopus: always 48000 Hz, 192k VBR |
| Not audio (jpg, txt, ...) or unreadable | left in the input folder |

Tags after conversion:

1. All text tags are copied (title, artist, album, album artist, date, track/disc, genre,
   composer, comment, ...), as well as the lyrics and the embedded cover (covers bigger than
   1000 px are shrunk to a JPEG when music-autotag is available).
2. Missing title/artist come from the file name (`Artist - Title.ext`).
3. A `Song.lrc` next to the song is embedded as lyrics, then deleted.
4. **music-autotag** looks up lyrics and covers that are still missing online.
   "Also re-check existing lyrics/tags" runs its full check (slower).

A converted file replaces its original only after it has been checked: codec opus,
48000 Hz, same length as the source. If anything fails, the original stays where it is
and the error is logged. **Stop** cancels running conversions at once; their sources are kept.

Page options:

- **Helpers (MusicHandleCode)**: optional folder containing `music-autotag/` (online lyrics
  and covers) and `ncm2music.py` (NetEase `.ncm`). The Tools badges show what was found;
  hover a red badge for the reason. `MUSIC_HANDLE_CODE` / `MUSIC_AUTOTAG_DIR` also work.
- **Parallel jobs**: files processed at once.
- **If output file exists**: *Skip* (leave the source in the input folder), *Keep both*
  (`Song (2).opus`) or *Overwrite*. When two input files give the same name (`Song.flac`
  and `Song.mp3`), the better one wins: an existing Opus, then lossless, then higher bitrate.
- **Preview only**: changes nothing and writes the plan to the log.

Folders and options are remembered between runs.

Everything is written to `<output>/_MusicFilter_logs/`:

- `run-DATE_TIME.csv`: one row per file: time, action (`moved`, `converted`, `remuxed`,
  `skipped`, `ignored`, `error`, `removed-empty-folder`), source, destination, source format,
  result format, what music-autotag did, and notes (`title from file name`, ...)
- `run-DATE_TIME.log`: the same as shown in the window
- `history.csv`: all runs, appended
- `preview-*.csv/.log`: preview runs

Input sub-folders left empty after a run are removed.

Without a window:

```bash
python main.py filter -i ~/Downloads/music -o ~/Music/Library          # run
python main.py filter -i IN -o OUT --dry-run                           # preview
python main.py filter -i IN -o OUT -j 8 --on-exists keep-both --no-online
python main.py filter -i IN -o OUT --helpers /path/to/MusicHandleCode
```

# Common

## Requirements

- Python 3.10+
- Python packages from `requirements.txt`: PyQt5; mutagen (Music Filter); requests,
  Pillow, cryptography (optional music-autotag / ncm2music helpers)
- FFmpeg tools in `PATH`:
  - `ffmpeg`
  - `ffprobe`

## Environment Setup

Use the `EnvSetup` folder for automated dependency setup on Windows, Linux, or macOS.

Windows:

```bat
EnvSetup\setup_windows.bat
```

Linux / macOS:

```bash
bash EnvSetup/setup_unix.sh
```

The setup creates `.venv`, upgrades `pip`, installs `requirements.txt`, and checks whether FFmpeg tools are available. If FFmpeg is missing, it prints the recommended install command for the current platform.

Manual Python dependency install is still possible:

```bash
pip install -r requirements.txt
```

## Run

```bash
python main.py
```

## UI Settings

Font size and layout values are read from `app/config.evn` (restart after changing):

- `FONT_SIZE`, `LOG_FONT_SIZE`: point sizes for the UI and the log.
- `TABLE_ROW_HEIGHT`: minimum table row height in pixels (raised automatically if the font needs more).
- `LOG_MAX_HEIGHT`: initial log panel height in pixels (capped to a quarter of the window; drag the divider to change it).
