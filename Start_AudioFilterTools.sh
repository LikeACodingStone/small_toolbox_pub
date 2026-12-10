#!/usr/bin/env bash
# Start Audio Filter Tools on Linux (the Linux counterpart of Start_AudioFilterTools.bat).
# Run it from a terminal or double-click it in the file manager ("Run").
# The first run creates .venv in the project folder and installs the Python
# packages (EnvSetup/setup_env.sh); later runs start the app straight away.
set -uo pipefail

# The project folder, even when this script is started through a symlink.
ROOT="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
cd "$ROOT" || exit 1
VENV_PY="$ROOT/.venv/bin/python"
STARTUP_LOG="$ROOT/logs/startup.log"
mkdir -p "$ROOT/logs"

# Without a terminal (double-click) errors would be invisible: show a dialog too.
fail() {
    echo "$1" >&2
    echo "$(date '+%F %T') $1" >>"$STARTUP_LOG"
    if [ ! -t 1 ]; then
        if command -v zenity >/dev/null 2>&1; then
            zenity --error --title="Audio Filter Tools" --text="$1" 2>/dev/null
        elif command -v notify-send >/dev/null 2>&1; then
            notify-send "Audio Filter Tools" "$1"
        fi
    fi
    exit 1
}

[ -f "$ROOT/main.py" ] || fail "main.py was not found in $ROOT. Keep this script in the Audio Filter Tools project folder."
[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] || fail "No graphical desktop found (DISPLAY is not set). Start it from a desktop session."

if ! "$VENV_PY" -c "import PyQt5.QtWidgets, mutagen" >/dev/null 2>&1; then
    echo "Python environment is not ready. Running setup (first start only)..."
    if [ -t 1 ]; then
        bash "$ROOT/EnvSetup/setup_env.sh" || fail "Setup failed. See the messages above."
    else
        bash "$ROOT/EnvSetup/setup_env.sh" >>"$STARTUP_LOG" 2>&1 \
            || fail "Setup failed. See $STARTUP_LOG for details."
    fi
    "$VENV_PY" -c "import PyQt5.QtWidgets, mutagen" >/dev/null 2>&1 \
        || fail "Setup finished but PyQt5 or mutagen still cannot be imported. See $STARTUP_LOG."
fi

# Do not write .pyc files (the project may live on a shared folder); UTF-8 file names in logs.
export PYTHONDONTWRITEBYTECODE=1
export PYTHONUTF8=1

"$VENV_PY" "$ROOT/main.py" "$@"
status=$?
[ "$status" -eq 0 ] || fail "Audio Filter Tools exited with an error ($status). Check logs/debug.log for details."
