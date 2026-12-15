#!/bin/bash
# One-time setup: own venv (SongToTabData/venvs/SongSeparator) with ROCm PyTorch + Demucs (independent of ComfyUI's venv).
set -e
cd "$(dirname "${BASH_SOURCE[0]}")"
VENV="${SONGTOTAB_DATA:-$(realpath ../SongToTabData)}/venvs/SongSeparator"   # venvs live with the generated files, not in the project
mkdir -p "$(dirname "$VENV")"
[ -d "$VENV" ] || python3 -m venv "$VENV"
source "$VENV/bin/activate"
pip install --upgrade pip
pip install torch torchaudio --index-url https://download.pytorch.org/whl/rocm6.4
pip install -r requirements.txt
echo "Setup done."
