#!/usr/bin/env bash
set -euo pipefail

# MOSS-SoundEffect v2 isolated Python 3.12 + PyTorch 2.9/CUDA 12.8 setup.
# The model checkpoint is NOT downloaded here. After installation, discard
# uv/pip wheel caches so Kaggle's limited disk is available for the checkpoint.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_DIR="${MOSS_REPO_DIR:-$ROOT/.external/MOSS-TTS}"
VENV_DIR="${MOSS_VENV_DIR:-$ROOT/.venvs/moss}"
PYTORCH_INDEX="${PYTORCH_INDEX_URL:-https://download.pytorch.org/whl/cu128}"
MOSS_PY="$VENV_DIR/bin/python"

if ! command -v git >/dev/null 2>&1; then
  echo "Git is required to install MOSS." >&2
  exit 2
fi

if ! command -v uv >/dev/null 2>&1; then
  python3 -m pip install --user --upgrade uv
  export PATH="$HOME/.local/bin:$PATH"
fi
command -v uv >/dev/null 2>&1 || { echo "uv installation failed." >&2; exit 2; }

if [[ ! -d "$REPO_DIR/.git" ]]; then
  mkdir -p "$(dirname "$REPO_DIR")"
  git clone --depth 1 https://github.com/OpenMOSS/MOSS-TTS.git "$REPO_DIR"
fi

if [[ ! -x "$MOSS_PY" ]]; then
  mkdir -p "$(dirname "$VENV_DIR")"
  uv venv --python 3.12 "$VENV_DIR"
fi

# Reuse a complete environment. If it is incomplete, install the upstream
# inference-only extra in an isolated Python 3.12 environment.
if "$MOSS_PY" -c "import torch; from moss_soundeffect_v2 import MossSoundEffectPipeline" >/dev/null 2>&1; then
  echo "Existing MOSS environment detected; checking pinned versions before reuse."
else
  uv pip install --python "$MOSS_PY" --index-strategy unsafe-best-match \
    --extra-index-url "$PYTORCH_INDEX" -e "$REPO_DIR/moss_soundeffect_v2[torch-cu128]"
fi

"$MOSS_PY" - <<'PY'
import sys
import torch
from moss_soundeffect_v2 import MossSoundEffectPipeline
print("Python:", sys.version.split()[0])
print("MOSS package import: OK")
print("PyTorch:", torch.__version__)
print("CUDA available:", torch.cuda.is_available())
if sys.version_info[:2] != (3, 12):
    raise SystemExit("Expected isolated Python 3.12.")
if not torch.__version__.startswith("2.9.0"):
    raise SystemExit("Expected upstream-pinned PyTorch 2.9.0.")
if not torch.cuda.is_available():
    raise SystemExit("CUDA is unavailable in the MOSS environment.")
for i in range(torch.cuda.device_count()):
    p = torch.cuda.get_device_properties(i)
    print(f"GPU {i}: {p.name}, {p.total_memory / 1024**3:.2f} GiB")
print("MOSS environment check passed. Model weights are NOT downloaded.")
PY

# uv may keep several GB of downloaded CUDA wheels when it cannot hardlink
# across Kaggle filesystems. Those cached wheels are not needed after install.
echo "Cleaning disposable package caches..."
uv cache clean || true
python3 -m pip cache purge || true
rm -rf /tmp/uv-* /tmp/pip-* 2>/dev/null || true

FREE_GIB="$(python3 - <<'PY'
import shutil
print(f"{shutil.disk_usage('/kaggle/working' if __import__('pathlib').Path('/kaggle/working').exists() else '.').free / 1024**3:.2f}")
PY
)"
echo "Free disk after package-cache cleanup (GiB): $FREE_GIB"
echo "MOSS environment ready: $MOSS_PY"
echo "No model checkpoint was downloaded."
