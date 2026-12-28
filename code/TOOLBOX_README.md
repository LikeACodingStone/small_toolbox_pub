# Small Toolbox

`toolbox.py` shows every tool as an icon, grouped by category. Run it from the repository root:

```bash
./Envsetup/setup_env.sh      # once; Windows: Envsetup\setup_env.bat
./run_toolbox_linux.sh       # Windows: run_toolbox_win.bat
```

Click an icon for its description, Launch, Stop, Source and output; double-click to launch.

## Install as an application

```bash
./install_desktop.sh                  # app menu, desktop icon, start at login
./install_desktop.sh --no-autostart   # without starting at login
./install_desktop.sh --remove
```

Windows: `install_desktop.bat` (`--remove` to undo). Run it again if the folder moves.

## What the icons mean

| Icon | Meaning | Button |
|---|---|---|
| Colour | ready | Launch |
| Colour, amber arrow | built, but its Python environment is missing | Set up (`Envsetup/setup_tools.py`) |
| Dashed, blue arrow | the packager can build it | Install (worktree, then `./package.sh`) |
| Dashed, `</>` | nothing to launch from here (Android, scripts, not packaged) | Source |

Install and Set up are offered on Linux only.

## Adding a tool

Create a branch named `CategoryNN_Name`. It appears by itself (the window rescans every 15 s;
Refresh also fetches `origin`). A new category gets its own colour. To customise:

- `icon.png` or `icon.svg` at the top of the branch: its picture. Otherwise initials are drawn.
- an entry in `code/tool_catalog.json`: title, summary, feature list and a built-in glyph.
  Otherwise the branch name and the first line of its `README.md` are used.

To make it launchable add `toolbox_linux/<name>.sh` (and `toolbox_win/<name>.bat`).
