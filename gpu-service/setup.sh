#!/bin/sh
# Install into a dedicated directory using a CUDA-capable Python as the base.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
base=${ELDER_SERVICE_HOME:?Set ELDER_SERVICE_HOME to a dedicated installation directory}
python=${CUDA_PYTHON:-python3.11}
mkdir -p "$base"
"$python" -m venv --system-site-packages "$base/venv"
"$base/venv/bin/python" -c 'import torch, torchaudio; assert torch.cuda.is_available(), "CUDA runtime required"'
"$base/venv/bin/pip" install -r "$here/requirements.txt"
if [ ! -d "$base/CosyVoice/.git" ]; then git clone https://github.com/FunAudioLLM/CosyVoice.git "$base/CosyVoice"; fi
git -C "$base/CosyVoice" checkout --detach 074ca6dc9e80a2f424f1f74b48bdd7d3fea531cc
git -C "$base/CosyVoice" submodule update --init --recursive
"$base/venv/bin/python" "$here/../skills/elder-voice-dialogue/support/models.py" gpu "$base/models"
