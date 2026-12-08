#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIPER_BIN="${PIPER_BIN:-$ROOT/.venvs/piper/bin/piper}"
SCENES="${SCENES:-$ROOT/build/scenes.json}"
VOICE_CAST="${VOICE_CAST:-$ROOT/build/approved_voice_cast.json}"
OUTPUT_DIR="${OUTPUT_DIR:-$ROOT/build/dialogue_audio}"
MANIFEST="${MANIFEST:-$ROOT/build/dialogue_audio_manifest.json}"

[[ -x "$PIPER_BIN" ]] || { echo "Piper executable missing: $PIPER_BIN. Run scripts/setup_piper.sh first." >&2; exit 1; }
[[ -f "$SCENES" ]] || { echo "Scene dialogue file missing: $SCENES" >&2; exit 1; }
[[ -f "$VOICE_CAST" ]] || { echo "Approved voice cast missing: $VOICE_CAST" >&2; exit 1; }

cd "$ROOT"
python3 -m voice.synthesis "$SCENES" "$VOICE_CAST" \
  --backend piper --piper-executable "$PIPER_BIN" \
  --output-dir "$OUTPUT_DIR" --manifest "$MANIFEST"
echo "Dialogue synthesis completed. Inspect the manifest and listen to the WAV files before approval."
