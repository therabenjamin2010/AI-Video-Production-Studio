#!/usr/bin/env bash
set -euo pipefail

# Kaggle-friendly MOSS setup. Uses a lightweight Python 3.12 uv environment
# that reuses Kaggle's preinstalled system PyTorch/CUDA instead of duplicating it.
# This setup never downloads the 10 GB model weights.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_DIR="${MOSS_REPO_DIR:-$ROOT/.external/MOSS-TTS}"
VENV_DIR="${MOSS_VENV_DIR:-$ROOT/.venvs/moss}"
PYTORCH_INDEX="${PYTORCH_INDEX_URL:-https://download.pytorch.org/whl/cu128}"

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
  git clone https://github.com/OpenMOSS/MOSS-TTS.git "$REPO_DIR"
fi

if [[ ! -x "$VENV_DIR/bin/python" ]]; then
  mkdir -p "$(dirname "$VENV_DIR")"
  uv venv --python 3.12 --system-site-packages "$VENV_DIR"
fi

MOSS_PY="$VENV_DIR/bin/python"

# Preserve a working environment: do not reinstall or upgrade its packages.
if "$MOSS_PY" -c "import torch; from moss_soundeffect_v2 import MossSoundEffectPipeline" >/dev/null 2>&1; then
  echo "Existing MOSS Python environment detected; reusing it without reinstalling packages."
else
  uv pip install --python "$MOSS_PY" -e "$REPO_DIR/moss_soundeffect_v2"
fi

"$MOSS_PY" - <<'PY'
import torch
from moss_soundeffect_v2 import MossSoundEffectPipeline
print("MOSS package import: OK")
print("PyTorch:", torch.__version__)
print("CUDA available:", torch.cuda.is_available())
if not torch.cuda.is_available():
    raise SystemExit("MOSS environment installed, but CUDA is unavailable.")
for i in range(torch.cuda.device_count()):
    p = torch.cuda.get_device_properties(i)
    print(f"GPU {i}: {p.name}, {p.total_memory / 1024**3:.2f} GiB")
print("MOSS environment check passed. Model weights are NOT downloaded by this setup step.")
PY

echo "MOSS environment ready: $MOSS_PY"
echo "MOSS reuses Kaggle system PyTorch/CUDA; no duplicate torch/cu128 wheel stack is installed."
echo "MOSS-SoundEffect v2 upstream inference defaults to BF16. Tesla T4 FP16 is experimental and is tested separately; this setup does not download model weights."
