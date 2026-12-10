# Audio Filter Tools

PyQt5 desktop utility for cross-platform song synchronization and merge workflows.

## Features

- Windows and Ubuntu; English UI with a light theme and 14px text (design: `docs/design/song_sync_redesign.svg`).
- **Song Sync**: compare Folder A and Folder B.
  - Folder cards show what each side is (phone/ADB, network share, local folder), its song count and whether it is writable. ⇄ swaps the sides.
  - **Compare** drop-down: *Names only* (artist + title from the file name), *Folder structure* (see below) or *Tag info*, which also compares the embedded cover image and lyrics of every song on both sides (title, artist, album and other tags are ignored). After the scan you get a summary of what differs; songs whose cover or lyrics differ are listed as "Tags differ", and selecting one shows its A and B cover and lyrics side by side. **Sync tags A → B / B → A** copies the cover and lyrics of the ticked songs across; no other tag and no audio is changed.
  - Summary tiles (only on A / only on B / differ / same) filter the table when clicked; search by artist, title or folder; tick the songs you want.
  - *Folder structure* makes Folder B a mirror of Folder A (A is the master and is never changed). "Mirror N to B →" gives B every sub-folder of A, empty ones included, and every file of A at the same place:
    - songs missing on B are copied;
    - songs B has in another folder (same song, format and size) are moved there on B instead of copied again ("Wrong place");
    - songs at the same place with a different file size are replaced by A's copy ("Changed");
    - covers, lyrics and other non-audio files are copied or updated as well;
    - songs only on B are listed unticked and deleted only when you tick them; other files only on B are left alone;
    - folders left empty on B are removed. Upper/lower case in paths is ignored, so a phone and a Windows or Samba folder compare the same way; hidden folders (such as `.thumbnails`) are skipped.
  - "Copy N to B →", "← Copy N to A" and a Delete… menu. Each row shows Copied / Copying / Failed (with the reason) / Waiting.
- **Merge folders**: merge up to five folders into one, skipping songs the target already has.
- **Clean up folder**: delete numbered copies such as `(1)` and duplicate songs (keeping `.opus` first), and strip leading track numbers. Shows the counts and asks before changing anything.
- All long work runs in the background with a progress panel (count, failures, time left, Pause, Cancel, Retry failed), so the window never freezes.
- Collapsible log with an errors-only filter; full logs in `logs/app.log` and `logs/debug.log`.
- Folder paths and the compare mode are remembered between runs.
- Supported audio extensions: `.mp3`, `.flac`, `.opus`, `.aac`. Cover/lyrics are read from ID3 (mp3/aac), FLAC and Ogg Opus tags.
- Temporary installer/cache files in `installed/` (Ubuntu) or `%LOCALAPPDATA%\AudioFilterTools` (Windows).

## Path Examples

```text
C:\Music
/home/user/Music
\\server\share\Music
adb:/sdcard/Music
adb:DEVICE_SERIAL:/sdcard/Music
```

ADB requires `adb` in PATH.

## Windows (local folder or Samba share)

Double-click `Start_AudioFilterTools.bat`. It works from a local copy or straight from the Samba share, for example:

```text
\\172.30.2.200\19890604\small_toolbox_pub\.worktrees\Audio01\Start_AudioFilterTools.bat
```

- Requires Python 3.9+ from python.org on the Windows PC (tick "Add python.exe to PATH").
- On the first run on each PC it runs `EnvSetup\setup_env.bat` automatically, which creates the
  virtual environment in `%LOCALAPPDATA%\AudioFilterTools\venv` (on the PC, not on the share), so it never
  conflicts with the Linux `.venv` in the project folder. Set `AFT_HOME` to use another location.
- Logs are still written to `logs\` in the project folder.
- To reinstall the packages, run `EnvSetup\setup_env.bat`, or delete `%LOCALAPPDATA%\AudioFilterTools`.
- If Windows shows a security warning when you start the file from `\\server\...`, add the server to
  Internet Options > Security > Local intranet > Sites, or map the share to a drive letter.

## Ubuntu

Easiest: run the start script from a terminal, or double-click it in the file manager (choose "Run"):

```bash
./Start_AudioFilterTools.sh
```

- The first start creates `.venv` in the project folder and installs the packages
  (`EnvSetup/setup_env.sh`); later starts open the app straight away.
- It also works through a symlink, e.g. `ln -s "$PWD/Start_AudioFilterTools.sh" ~/bin/audio-filter-tools`.
- When started without a terminal, errors are shown in a dialog (zenity) and written to `logs/startup.log`.

Manual setup:

```bash
chmod +x EnvSetup/setup_env.sh
./EnvSetup/setup_env.sh
```

Run:

```bash
.venv/bin/python main.py
```



