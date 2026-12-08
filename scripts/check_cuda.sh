#!/usr/bin/env bash
set -euo pipefail

echo "=== NVIDIA driver ==="
if ! command -v nvidia-smi >/dev/null 2>&1; then
  echo "BLOCKED: nvidia-smi is unavailable. Run this inside a CUDA-enabled NVIDIA runtime." >&2
  exit 2
fi
nvidia-smi --query-gpu=name,memory.total,compute_cap --format=csv,noheader || nvidia-smi

PYTHON_BIN="${PYTHON_BIN:-python3}"
echo "=== Python / PyTorch CUDA ==="
"$PYTHON_BIN" - <<'PY'
try:
    import torch
except Exception as exc:
    raise SystemExit(f"BLOCKED: PyTorch is not importable in this Python environment: {exc}")
print("PyTorch:", torch.__version__)
print("CUDA available:", torch.cuda.is_available())
if not torch.cuda.is_available():
    raise SystemExit("BLOCKED: PyTorch cannot access CUDA.")
for index in range(torch.cuda.device_count()):
    props = torch.cuda.get_device_properties(index)
    print(f"GPU {index}: {props.name}; VRAM={props.total_memory / 1024**3:.2f} GiB; "
          f"compute capability={props.major}.{props.minor}")
if torch.cuda.device_count() == 0:
    raise SystemExit("BLOCKED: no CUDA GPU detected.")
print("CUDA environment check passed.")
PY
