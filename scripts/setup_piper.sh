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

# Kaggle's Python build may omit ensurepip. Create an isolated environment
# without bootstrapping pip inside it, then let the host pip target that venv.
# System-site-packages exposes the host pip to the bootstrap command only;
# application imports still resolve the environment's installed dependencies.
"$PYTHON_BIN" -m venv --system-site-packages --without-pip "$VENV_DIR"
PIPER_PY="$VENV_DIR/bin/python"
PIPER_BIN="$VENV_DIR/bin/piper"

if ! "$PYTHON_BIN" -m pip --version >/dev/null 2>&1; then
  echo "The host Python must provide pip to bootstrap the isolated Piper environment." >&2
  exit 1
fi
"$PYTHON_BIN" -m pip --python "$VENV_DIR" install --upgrade pip
if [[ -n "$PIPER_INDEX_URL" ]]; then
  "$PYTHON_BIN" -m pip --python "$VENV_DIR" install --index-url "$PIPER_INDEX_URL" piper-tts
else
  "$PYTHON_BIN" -m pip --python "$VENV_DIR" install piper-tts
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
