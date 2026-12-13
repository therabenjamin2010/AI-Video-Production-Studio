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
AUDIO_BACKEND="${AUDIO_BACKEND:-procedural}"
MUSIC_BACKEND="${MUSIC_BACKEND:-procedural}"
SEED="${AUDIO_SEED:-}"

[[ -f "$PLAN" ]] || { echo "Sound design plan missing: $PLAN" >&2; exit 1; }
if [[ "$AUDIO_BACKEND" == "moss" ]]; then
  command -v "$MOSS_PYTHON" >/dev/null 2>&1 || { echo "MOSS Python not found: $MOSS_PYTHON" >&2; exit 1; }
fi
case "$AUDIO_BACKEND" in moss|procedural|mock) ;; *) echo "AUDIO_BACKEND must be moss, procedural or mock" >&2; exit 2 ;; esac
case "$MUSIC_BACKEND" in none|acestep|procedural|mock) ;; *) echo "MUSIC_BACKEND must be none, acestep, procedural or mock" >&2; exit 2 ;; esac

cd "$ROOT"
PYTHON_BIN="python"
if [[ "$AUDIO_BACKEND" == "moss" ]]; then PYTHON_BIN="$MOSS_PYTHON"; fi
ARGS=( -m audio.generative "$PLAN" --backend "$AUDIO_BACKEND" --device "$MOSS_DEVICE" --dtype "$MOSS_DTYPE" --music-backend "$MUSIC_BACKEND" --acestep-server "$ACE_STEP_SERVER" --timeout "$TIMEOUT" --output-dir "$OUTPUT_DIR" --output-plan "$OUTPUT_PLAN" )
if [[ -n "$ACE_STEP_API_KEY" ]]; then ARGS+=( --acestep-api-key "$ACE_STEP_API_KEY" ); fi
if [[ -n "$SEED" ]]; then ARGS+=( --seed "$SEED" ); fi
PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON_BIN" "${ARGS[@]}"
echo "Sound generation finished. Check generated_sound_design_plan.json and audition every new asset."
