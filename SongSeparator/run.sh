#!/bin/bash
# Usage: ./run.sh                      -> uses config.toml (input.dir etc.)
#        ./run.sh /path/to/songs [opts] -> overrides the input folder
#        ./run.sh --stems drums,guitar  -> override any other option
set -e
cd "$(dirname "${BASH_SOURCE[0]}")"
ARGS=()
if [ $# -gt 0 ] && [[ "$1" != -* ]]; then ARGS+=("$(realpath "$1")"); shift; fi
export PYTHONDONTWRITEBYTECODE=1
source "${SONGTOTAB_DATA:-$(realpath ../SongToTabData)}/venvs/SongSeparator/bin/activate"
export HSA_OVERRIDE_GFX_VERSION=11.0.0   # RX 7700/7800 XT (same as runComfyUI.sh)
exec python separate.py "${ARGS[@]}" "$@"
