#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIPER_PY="${PIPER_PY:-$ROOT/.venvs/piper/bin/python}"
VOICE_DIR="${PIPER_VOICE_DIR:-$ROOT/models/piper}"
CATALOG="${PIPER_CATALOG:-$ROOT/audio/piper_voice_catalog.json}"
VOICE_IDS_TEXT="${PIPER_VOICES:-en_US-kristin-medium}"

[[ -x "$PIPER_PY" ]] || { echo "Piper Python not found: $PIPER_PY. Run scripts/setup_piper.sh first." >&2; exit 1; }
mkdir -p "$VOICE_DIR" "$(dirname "$CATALOG")"
read -r -a VOICE_IDS <<< "$VOICE_IDS_TEXT"
[[ "${#VOICE_IDS[@]}" -gt 0 ]] || { echo "Set PIPER_VOICES to one or more Piper voice IDs." >&2; exit 1; }

"$PIPER_PY" -m piper.download_voices --download-dir "$VOICE_DIR" "${VOICE_IDS[@]}"

ROOT="$ROOT" VOICE_DIR="$VOICE_DIR" CATALOG="$CATALOG" VOICE_IDS_TEXT="$VOICE_IDS_TEXT" python3 - <<'PY'
import hashlib
import json
import os
import urllib.request
from pathlib import Path

root = Path(os.environ["ROOT"]).resolve()
voice_dir = Path(os.environ["VOICE_DIR"]).resolve()
catalog = Path(os.environ["CATALOG"]).resolve()
ids = os.environ["VOICE_IDS_TEXT"].split()

# Pinned public-domain female voice. The MD5 is the digest in the upstream
# Piper voices manifest for the pinned en_US-kristin-medium checkpoint.
PINNED = {
    "en_US-kristin-medium": {
        "revision": "b145f2ac26522d6a2ccde0164b7b0e48b1e3199c",
        "md5": "5fed42d2296baca042e2bf74785db725",
        "license_status": "public_domain",
        "license_basis": "LibriVox public-domain recordings; trained from scratch",
    }
}
entries = []
for voice_id in ids:
    model = voice_dir / f"{voice_id}.onnx"
    config = Path(str(model) + ".json")
    card = voice_dir / f"{voice_id}.MODEL_CARD"
    if not model.is_file() or model.stat().st_size == 0 or not config.is_file() or config.stat().st_size == 0:
        raise SystemExit(f"Voice download incomplete: expected {model.name} and {config.name}")

    parts = voice_id.split("-")
    if len(parts) != 3:
        raise SystemExit(f"Unexpected Piper voice ID format: {voice_id}")
    language, speaker, quality = parts
    language_folder = language.split("_", 1)[0].lower()
    revision = PINNED.get(voice_id, {}).get("revision", "main")
    model_card_url = (
        "https://huggingface.co/rhasspy/piper-voices/resolve/"
        f"{revision}/{language_folder}/{language}/{speaker}/{quality}/MODEL_CARD"
    )
    with urllib.request.urlopen(model_card_url, timeout=60) as response:
        card_bytes = response.read()
    if not card_bytes:
        raise SystemExit(f"Empty MODEL_CARD for {voice_id}")
    card.write_bytes(card_bytes)
    card_text = card_bytes.decode("utf-8", errors="replace")

    md5 = hashlib.md5(model.read_bytes()).hexdigest()
    pinned = PINNED.get(voice_id)
    if pinned and md5 != pinned["md5"]:
        raise SystemExit(
            f"{voice_id} checkpoint digest mismatch: got {md5}, expected {pinned['md5']}. "
            "Refusing to label an unverified checkpoint public-domain."
        )
    if pinned and "License: public domain" in card_text and "Trained from scratch" in card_text:
        license_status = pinned["license_status"]
        license_basis = pinned["license_basis"]
    else:
        license_status = "review_required"
        license_basis = "No pre-approved commercial-use determination; review this exact MODEL_CARD."

    try:
        relative_model = model.relative_to(root).as_posix()
        relative_config = config.relative_to(root).as_posix()
        relative_card = card.relative_to(root).as_posix()
    except ValueError:
        raise SystemExit("PIPER_VOICE_DIR must be inside the studio repository for project-relative catalog paths")

    entries.append({
        "voice_id": voice_id,
        "provider": "piper",
        "model_name": relative_model,
        "language": language.replace("_", "-"),
        "license_status": license_status,
        "license_basis": license_basis,
        "model_card": relative_card,
        "model_card_url": model_card_url,
        "model_card_sha256": hashlib.sha256(card_bytes).hexdigest(),
        "model_md5": md5,
        "model_config": relative_config,
        "runtime_license": "GPL-3.0-or-later",
    })

catalog.parent.mkdir(parents=True, exist_ok=True)
catalog.write_text(json.dumps({
    "schema_version": "1.0.0",
    "voices": entries,
    "notes": [
        "Commercial-use status is per voice and based on the exact downloaded MODEL_CARD.",
        "Only the pinned en_US-kristin-medium checkpoint is marked public_domain by this script.",
        "The Piper runtime is GPL-3.0-or-later; comply with its terms if distributing/bundling it.",
        "Human audition and explicit cast approval remain required."
    ]
}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"Verified {len(entries)} Piper voice model(s). Catalog: {catalog.relative_to(root)}")
for entry in entries:
    print(f"{entry['voice_id']}: license_status={entry['license_status']} card={entry['model_card']}")
PY
echo "Voice files downloaded and cataloged. No dialogue has been synthesized."
