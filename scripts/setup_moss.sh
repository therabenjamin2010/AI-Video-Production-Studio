#!/usr/bin/env bash
set -euo pipefail

# Lean MOSS-SoundEffect v2 inference runtime for Kaggle T4.
# Deliberately excludes the Gradio demo, torchvision, torchcodec and training extras.
# Keeps CUDA PyTorch + torchaudio and every dependency imported by the inference path.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_DIR="${MOSS_REPO_DIR:-$ROOT/.external/MOSS-TTS}"
VENV_DIR="${MOSS_VENV_DIR:-$ROOT/.venvs/moss}"
PYTORCH_INDEX="${PYTORCH_INDEX_URL:-https://download.pytorch.org/whl/cu128}"
MOSS_PY="$VENV_DIR/bin/python"

if ! command -v git >/dev/null 2>&1; then echo "Git is required." >&2; exit 2; fi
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

if "$MOSS_PY" -c "import torch, torchaudio; from moss_soundeffect_v2 import MossSoundEffectPipeline" >/dev/null 2>&1; then
  echo "Complete lean MOSS inference environment detected; reusing it."
else
  echo "Installing pinned CUDA runtime first..."
  uv pip install --python "$MOSS_PY" --index-strategy unsafe-best-match \
    --extra-index-url "$PYTORCH_INDEX" \
    "torch==2.9.0+cu128" "torchaudio==2.9.0+cu128"

  echo "Installing MOSS package without its demo/training dependency extras..."
  uv pip install --python "$MOSS_PY" --no-deps -e "$REPO_DIR/moss_soundeffect_v2"

  echo "Installing inference-path dependencies (Gradio, torchvision and torchcodec omitted)..."
  uv pip install --python "$MOSS_PY" \
    "numpy==1.26.4" "einops==0.8.2" "pillow==12.2.0" \
    "tqdm==4.67.3" "safetensors==0.7.0" "transformers==4.57.1" \
    "diffusers==0.37.1" "ftfy==6.3.1" "regex==2026.4.4" \
    "soundfile==0.13.1" "imageio==2.37.3" "typing-extensions>=4.10" \
    "descript-audiotools==0.7.2"
fi

"$MOSS_PY" - <<'PY'
import sys, importlib.util, os
import torch, torchaudio
from moss_soundeffect_v2 import MossSoundEffectPipeline
print("Python:", sys.version.split()[0])
print("MOSS package import: OK")
print("PyTorch:", torch.__version__)
print("TorchAudio:", torchaudio.__version__)
print("CUDA available:", torch.cuda.is_available())
for optional in ("gradio", "torchvision", "torchcodec"):
    print(f"Optional package {optional} installed:", importlib.util.find_spec(optional) is not None)
if sys.version_info[:2] != (3, 12):
    raise SystemExit("Expected isolated Python 3.12.")
if not torch.__version__.startswith("2.9.0+cu128"):
    raise SystemExit("Expected pinned PyTorch 2.9.0+cu128.")
if not torchaudio.__version__.startswith("2.9.0+cu128"):
    raise SystemExit("Expected pinned torchaudio 2.9.0+cu128.")
if not torch.cuda.is_available() and os.environ.get("MOSS_ALLOW_CPU_PREFLIGHT") != "1":
    raise SystemExit("CUDA is unavailable. Set MOSS_ALLOW_CPU_PREFLIGHT=1 only for storage/package audits; this does not enable inference.")
if not torch.cuda.is_available():
    print("CPU-only package/disk preflight mode: inference remains disabled.")
for i in range(torch.cuda.device_count()):
    p = torch.cuda.get_device_properties(i)
    print(f"GPU {i}: {p.name}, {p.total_memory / 1024**3:.2f} GiB")
print("MOSS lean inference environment check passed. Model weights NOT downloaded.")
PY

echo "Cleaning disposable package caches..."
uv cache clean || true
python3 -m pip cache purge || true
# HF_HOME is set by the smoke notebook under /kaggle/working/.cache.
# At this point no MOSS checkpoint has been downloaded, so this is a disposable
# setup/download cache and can be removed without touching model weights.
if [[ -n "${HF_HOME:-}" && -d "${HF_HOME}" ]]; then
  expected_hf_home="/kaggle/working/.cache/huggingface"
  if [[ "${HF_HOME}" == "${expected_hf_home}" ]]; then
    echo "Removing allowlisted disposable Hugging Face setup cache: ${HF_HOME}"
    rm -rf -- "${HF_HOME}"
  else
    echo "Preserving HF_HOME outside the explicit Kaggle cache allowlist: ${HF_HOME}"
  fi
fi
rm -rf /tmp/uv-* /tmp/pip-* 2>/dev/null || true
FREE_GIB="$(python3 - <<'PY'
import shutil
from pathlib import Path
target = '/kaggle/working' if Path('/kaggle/working').exists() else '.'
print(f"{shutil.disk_usage(target).free / 1024**3:.2f}")
PY
)"
echo "Free disk after package-cache cleanup (GiB): $FREE_GIB"
echo "MOSS environment ready: $MOSS_PY"
echo "No model checkpoint was downloaded."
