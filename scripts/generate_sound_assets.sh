#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLAN="${SOUND_DESIGN_PLAN:-$ROOT/build/sound_design_plan.json}"
OUTPUT_DIR="${OUTPUT_DIR:-$ROOT/build/generated_audio}"
OUTPUT_PLAN="${OUTPUT_PLAN:-$ROOT/build/generated_sound_design_plan.json}"
MOSS_PYTHON="${MOSS_PYTHON:-python}"
MOSS_DEVICE="${MOSS_DEVICE:-cuda}"
MOSS_DTYPE="${MOSS_DTYPE:-float16}"
ACE_STEP_SERVER="${ACE_STEP_SERVER:-http://127.0.0.1:8001}"
ACE_STEP_API_KEY="${ACE_STEP_API_KEY:-}"
TIMEOUT="${AUDIO_GENERATION_TIMEOUT:-1800}"

[[ -f "$PLAN" ]] || { echo "Sound design plan missing: $PLAN" >&2; exit 1; }
command -v "$MOSS_PYTHON" >/dev/null 2>&1 || { echo "MOSS Python not found: $MOSS_PYTHON" >&2; exit 1; }

cd "$ROOT"
ARGS=( -m audio.generative "$PLAN" --backend moss --device "$MOSS_DEVICE" --dtype "$MOSS_DTYPE" --music-backend acestep --acestep-server "$ACE_STEP_SERVER" --timeout "$TIMEOUT" --output-dir "$OUTPUT_DIR" --output-plan "$OUTPUT_PLAN" )
if [[ -n "$ACE_STEP_API_KEY" ]]; then ARGS+=( --acestep-api-key "$ACE_STEP_API_KEY" ); fi
PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}" "$MOSS_PYTHON" "${ARGS[@]}"
echo "Sound generation finished. Check generated_sound_design_plan.json and audition every new asset."
