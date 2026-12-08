# Audio Filter Tools

PyQt5 desktop utility for cross-platform song synchronization and merge workflows.

## Features

- Windows and Ubuntu platform detection.
- English UI with QSS styling and 25px base font.
- Runtime logs in `logs/`.
- Temporary installer/cache files in `installed/` (Ubuntu) or `%LOCALAPPDATA%\AudioFilterTools` (Windows).
- Mode A: compare two folders and sync/delete songs that only exist on one side.
- Mode B: merge songs from up to five source folders into one selected source folder target, skipping duplicates by artist + song name and writing progress to the merge log. If only one source folder is selected, Mode B cleans that folder internally: deletes numbered-copy files like `(1)`, removes duplicate songs while preferring `.opus`, and renames leading track numbers away.
- Supported audio extensions: `.mp3`, `.flac`, `.opus`, `.aac`.
- Local paths and mounted Samba paths are handled as normal folders.
- ADB paths are supported with `adb:` prefixes.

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

Setup:

```bash
chmod +x EnvSetup/setup_env.sh
./EnvSetup/setup_env.sh
```

Run:

```bash
.venv/bin/python main.py
```



