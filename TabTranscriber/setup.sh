#!/bin/bash
# One-time setup: own venv (SongToTabData/venvs/TabTranscriber) for transcribe_v2.py (independent of the other venvs and ComfyUI).
# basic-pitch is installed with --no-deps so TensorFlow is not pulled in; the ONNX model is used instead.
set -e
cd "$(dirname "${BASH_SOURCE[0]}")"
VENV="${SONGTOTAB_DATA:-$(realpath ../SongToTabData)}/venvs/TabTranscriber"   # venvs live with the generated files, not in the project
mkdir -p "$(dirname "$VENV")"
[ -d "$VENV" ] || python3 -m venv "$VENV"
source "$VENV/bin/activate"
pip install --upgrade pip
grep -v '^basic-pitch' requirements.txt | sed 's/#.*//' | grep -v '^\s*$' > "$VENV/requirements.filtered.txt"
pip install -r "$VENV/requirements.filtered.txt"
pip install basic-pitch --no-deps
python -I -c "import guitarpro, librosa, basic_pitch, onnxruntime; from basic_pitch import ICASSP_2022_MODEL_PATH as p; print('model:', p)"
echo "Setup done: $VENV"
