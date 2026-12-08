#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_DIR="${ACE_STEP_REPO_DIR:-$ROOT/.external/ACE-Step-1.5}"
UV_BIN="${UV_BIN:-uv}"
[[ -d "$REPO_DIR" ]] || { echo "ACE-Step repository not found: $REPO_DIR. Run scripts/setup_acestep.sh first." >&2; exit 1; }
command -v "$UV_BIN" >/dev/null 2>&1 || { echo "uv executable not found: $UV_BIN" >&2; exit 1; }
cd "$REPO_DIR"
export ACESTEP_INIT_LLM="${ACESTEP_INIT_LLM:-auto}"
exec "$UV_BIN" run acestep-api
