#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_NAME="${MOSS_ENV_NAME:-moss-soundeffect-v2}"
REPO_DIR="${MOSS_REPO_DIR:-$ROOT/.external/MOSS-TTS}"
PYTORCH_INDEX="${PYTORCH_INDEX_URL:-https://download.pytorch.org/whl/cu128}"

command -v conda >/dev/null 2>&1 || {
  echo "Conda is required for the isolated Python 3.12 environment. Install/use Miniconda or run this in a compatible GPU notebook." >&2
  exit 2
}
if ! conda env list | awk '{print $1}' | grep -qx "$ENV_NAME"; then
  conda create -y -n "$ENV_NAME" python=3.12
fi
if [[ ! -d "$REPO_DIR/.git" ]]; then
  mkdir -p "$(dirname "$REPO_DIR")"
  git clone https://github.com/OpenMOSS/MOSS-TTS.git "$REPO_DIR"
fi

conda run -n "$ENV_NAME" python -m pip install --upgrade pip
conda run -n "$ENV_NAME" python -m pip install --extra-index-url "$PYTORCH_INDEX" -e "$REPO_DIR/moss_soundeffect_v2[torch-cu128]"

conda run -n "$ENV_NAME" python - <<'PY'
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
print("MOSS environment check passed. Model weights will download on first inference.")
PY

echo "MOSS environment ready: $(conda run -n "$ENV_NAME" python -c 'import sys; print(sys.executable)')"
echo "Use MOSS_DEVICE=cuda MOSS_DTYPE=float16 when launching on Tesla T4."
