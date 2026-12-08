#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
VENV_DIR="${PIPER_VENV:-$ROOT/.venvs/piper}"
PIPER_INDEX_URL="${PIPER_INDEX_URL:-}"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Python executable not found: $PYTHON_BIN" >&2
  exit 1
fi

"$PYTHON_BIN" -m venv "$VENV_DIR"
PIPER_PY="$VENV_DIR/bin/python"
PIPER_BIN="$VENV_DIR/bin/piper"

"$PIPER_PY" -m pip install --upgrade pip
if [[ -n "$PIPER_INDEX_URL" ]]; then
  "$PIPER_PY" -m pip install --index-url "$PIPER_INDEX_URL" piper-tts
else
  "$PIPER_PY" -m pip install piper-tts
fi

if [[ ! -x "$PIPER_BIN" ]]; then
  echo "Piper package installed but CLI was not found at $PIPER_BIN" >&2
  exit 1
fi

echo "Piper runtime installed: $PIPER_BIN"
"$PIPER_BIN" --help >/dev/null
echo "Next: place a licensed Piper .onnx voice model and its .onnx.json companion in the project."
echo "Then add that model path to your voice catalog and run the dashboard audio-readiness check."
echo "No voice model was downloaded and no audio was generated."
