"""Build an audio-file QC manifest from the integrated audio timeline."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any


def manifest_from_timeline(timeline: dict[str, Any]) -> dict[str, Any]:
    assets = []
    seen = set()
    for event in timeline.get("events", []):
        path = event.get("audio_file")
        if not path:
            continue
        asset_id = str(event.get("event_id") or event.get("dialogue_id") or path)
        path_key = str(Path(path))
        if path_key in seen:
            continue
        seen.add(path_key)
        assets.append({"asset_id": asset_id, "path": str(path),
                       "kind": event.get("kind"), "scene_id": event.get("scene_id"),
                       "character_id": event.get("character_id")})
    return {"schema_version": "1.0.0", "source": "audio_timeline",
            "asset_count": len(assets), "assets": assets,
            "notes": ["Only timeline events with an audio_file are included.",
                      "QC inspects the files on disk; simulated or estimated dialogue is excluded."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Create an audio QC manifest from an audio timeline.")
    parser.add_argument("timeline", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/audio_qc_manifest.json"))
    args = parser.parse_args()
    timeline = json.loads(args.timeline.read_text(encoding="utf-8"))
    result = manifest_from_timeline(timeline)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Prepared {result['asset_count']} audio asset(s) for QC.")


if __name__ == "__main__":
    main()
