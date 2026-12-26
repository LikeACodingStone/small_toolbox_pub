#!/usr/bin/env bash
# Start the player from source. Usage: ./run_linux.sh [song.gp5]
set -euo pipefail
dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
env="$dir/.venv-linux"
if [[ ! -x "$env/bin/python" ]]; then
    python3 -m venv "$env" || { echo 'Ubuntu/Debian: sudo apt install python3-venv' >&2; exit 1; }
fi
if ! cmp -s "$dir/requirements.txt" "$env/.requirements-installed"; then
    "$env/bin/python" -m pip install -r "$dir/requirements.txt"
    cp -- "$dir/requirements.txt" "$env/.requirements-installed"
fi
exec "$env/bin/python" "$dir/gtp5_player.py" "$@"
