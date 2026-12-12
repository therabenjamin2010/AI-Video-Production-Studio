#!/usr/bin/env bash
set -euo pipefail

# Fail-closed MOSS-SoundEffect v2 environment check.
# Upstream explicitly requires an isolated Python 3.12 environment with its
# pinned PyTorch 2.9/CUDA 12.8 stack. Kaggle's Python 3.13 system packages
# cannot be reused by a Python 3.12 venv. Do not silently create a partial
# environment or download a second multi-GB Torch stack on a tight disk.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_DIR="${MOSS_REPO_DIR:-$ROOT/.external/MOSS-TTS}"
VENV_DIR="${MOSS_VENV_DIR:-$ROOT/.venvs/moss}"
MOSS_PY="$VENV_DIR/bin/python"

if [[ ! -d "$REPO_DIR/.git" ]]; then
  echo "BLOCKED: MOSS source checkout is missing: $REPO_DIR" >&2
  exit 2
fi

if [[ ! -x "$MOSS_PY" ]]; then
  cat >&2 <<'MSG'
BLOCKED: no prebuilt MOSS Python 3.12 environment is available.
MOSS-SoundEffect v2 upstream requires an isolated Python 3.12 environment
and its pinned PyTorch 2.9/CUDA 12.8 stack. Kaggle's Python 3.13 system
PyTorch cannot be shared with a Python 3.12 venv.
This script will not install another multi-GB Torch stack automatically.
MSG
  exit 3
fi

if ! "$MOSS_PY" - <<'PY'
import sys
import torch
from moss_soundeffect_v2 import MossSoundEffectPipeline
print("Python:", sys.version.split()[0])
print("PyTorch:", torch.__version__)
print("MOSS package import: OK")
print("CUDA available:", torch.cuda.is_available())
if sys.version_info[:2] != (3, 12):
    raise SystemExit("MOSS requires the isolated Python 3.12 environment.")
if not torch.cuda.is_available():
    raise SystemExit("CUDA is unavailable in the MOSS environment.")
if not torch.__version__.startswith("2.9.0"):
    raise SystemExit("Expected the upstream-pinned PyTorch 2.9.0 stack.")
PY
then
  echo "BLOCKED: existing MOSS environment failed compatibility checks; no packages were changed." >&2
  exit 4
fi

"$MOSS_PY" - <<'PY'
import torch
for i in range(torch.cuda.device_count()):
    p = torch.cuda.get_device_properties(i)
    print(f"GPU {i}: {p.name}, {p.total_memory / 1024**3:.2f} GiB")
print("MOSS environment check passed. Model weights are NOT downloaded.")
PY

echo "MOSS environment ready: $MOSS_PY"
echo "No package installation or model download was performed."
