#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIPER_PY="${PIPER_PY:-$ROOT/.venvs/piper/bin/python}"
VOICE_DIR="${PIPER_VOICE_DIR:-$ROOT/models/piper}"
CATALOG="${PIPER_CATALOG:-$ROOT/audio/piper_voice_catalog.json}"
VOICE_IDS_TEXT="${PIPER_VOICES:-en_US-lessac-medium en_US-amy-medium en_US-ryan-medium}"

[[ -x "$PIPER_PY" ]] || { echo "Piper Python not found: $PIPER_PY. Run scripts/setup_piper.sh first." >&2; exit 1; }
mkdir -p "$VOICE_DIR" "$(dirname "$CATALOG")"
read -r -a VOICE_IDS <<< "$VOICE_IDS_TEXT"
[[ "${#VOICE_IDS[@]}" -gt 0 ]] || { echo "Set PIPER_VOICES to one or more Piper voice IDs." >&2; exit 1; }

"$PIPER_PY" -m piper.download_voices --download-dir "$VOICE_DIR" "${VOICE_IDS[@]}"

ROOT="$ROOT" VOICE_DIR="$VOICE_DIR" CATALOG="$CATALOG" VOICE_IDS_TEXT="$VOICE_IDS_TEXT" python3 - <<'PY'
import json, os
from pathlib import Path
root = Path(os.environ["ROOT"]).resolve()
voice_dir = Path(os.environ["VOICE_DIR"]).resolve()
catalog = Path(os.environ["CATALOG"]).resolve()
ids = os.environ["VOICE_IDS_TEXT"].split()
entries = []
for voice_id in ids:
    model = voice_dir / f"{voice_id}.onnx"
    config = Path(str(model) + ".json")
    if not model.is_file() or model.stat().st_size == 0 or not config.is_file() or config.stat().st_size == 0:
        raise SystemExit(f"Voice download incomplete: expected {model.name} and {config.name}")
    try:
        relative_model = model.relative_to(root).as_posix()
    except ValueError:
        raise SystemExit("PIPER_VOICE_DIR must be inside the studio repository for project-relative catalog paths")
    language = voice_id.split("-")[0].replace("_", "-")
    entries.append({
        "voice_id": voice_id,
        "provider": "piper",
        "model_name": relative_model,
        "language": language,
        "license_status": "review_required",
        "model_config": str(config.relative_to(root).as_posix()),
    })
catalog.parent.mkdir(parents=True, exist_ok=True)
catalog.write_text(json.dumps({"schema_version":"1.0.0","voices":entries,
    "notes":["Check each voice model's license and attribution before commercial use.",
             "Voice recommendations require human audition and explicit approval."]},
    indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"Verified {len(entries)} Piper voice model(s). Catalog: {catalog.relative_to(root)}")
PY
echo "Voice files downloaded and cataloged. No dialogue has been synthesized."
