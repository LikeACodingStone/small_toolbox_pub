#!/usr/bin/env bash
# Launcher for SongToTab.
#   ./run_linux.sh setup              create both virtual environments (one time, downloads ROCm PyTorch)
#   ./run_linux.sh [tab arguments]    same as ./tab (default: status)
set -euo pipefail
cd "$(dirname "$0")"
DATA="${SONGTOTAB_DATA:-$PWD/SongToTabData}"
if [ "${1:-}" = "setup" ]; then
    SONGTOTAB_DATA="$DATA" SongSeparator/setup.sh
    SONGTOTAB_DATA="$DATA" TabTranscriber/setup.sh
    exit 0
fi
case "${1:-status}" in
    separate|transcribe|no-guitar)
        if [ ! -x "$DATA/venvs/SongSeparator/bin/python" ] || [ ! -x "$DATA/venvs/TabTranscriber/bin/python" ]; then
            echo "Virtual environments are missing. Run ./run_linux.sh setup first." >&2
            exit 1
        fi ;;
esac
exec ./tab "${@:-status}"
