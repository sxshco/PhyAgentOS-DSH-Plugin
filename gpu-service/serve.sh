#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
base=${ELDER_SERVICE_HOME:?Set ELDER_SERVICE_HOME}
export ELDER_MODEL_DIR="$base/models"
export PYTHONPATH="$base/CosyVoice:$base/CosyVoice/third_party/Matcha-TTS${PYTHONPATH:+:$PYTHONPATH}"
exec "$base/venv/bin/python" -m uvicorn server:app --app-dir "$here" --host 127.0.0.1 --port "${ELDER_SERVICE_PORT:-19238}" --no-access-log
