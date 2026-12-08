#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_DIR="${ACE_STEP_REPO_DIR:-$ROOT/.external/ACE-Step-1.5}"
REPO_URL="${ACE_STEP_REPO_URL:-https://github.com/ACE-Music/ACE-Step-1.5.git}"

if ! command -v uv >/dev/null 2>&1; then
  python3 -m pip install --user --upgrade uv
  export PATH="$HOME/.local/bin:$PATH"
fi
command -v git >/dev/null 2>&1 || { echo "Git is required to install ACE-Step." >&2; exit 2; }
if [[ ! -d "$REPO_DIR/.git" ]]; then
  mkdir -p "$(dirname "$REPO_DIR")"
  git clone "$REPO_URL" "$REPO_DIR"
fi
cd "$REPO_DIR"
uv sync
uv run acestep-api --help >/dev/null
echo "ACE-Step 1.5 installed. Its model weights are downloaded by the upstream runtime when first initialized."
echo "Start it with: ACE_STEP_REPO_DIR='$REPO_DIR' bash '$ROOT/scripts/start_acestep.sh'"
