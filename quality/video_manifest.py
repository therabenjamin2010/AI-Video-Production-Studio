"""Convert a localized video manifest into temporal/semantic analysis clip input."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any


def build_video_analysis_manifest(video_manifest: dict[str, Any],
                                  shots_document: Any,
                                  reference_assets: dict[str, Any] | None = None) -> dict[str, Any]:
    shots = shots_document.get("shots") if isinstance(shots_document, dict) else shots_document
    if not isinstance(shots, list):
        raise ValueError("shots input must contain a shots list")
    shot_map = {shot.get("shot_id"): shot for shot in shots if shot.get("shot_id")}
    reference_assets = reference_assets or {}
    reference_map = {item.get("subject_id"): item.get("local_path")
                     for item in reference_assets.get("assets", []) if item.get("subject_id") and item.get("local_path")}
    requests = {item.get("job_id"): item for item in video_manifest.get("requests", [])}
    clips = []
    for result in video_manifest.get("results", []):
        if result.get("status") != "succeeded" or not result.get("output_uri"):
            continue
        job_id = result.get("job_id")
        request = requests.get(job_id, {})
        shot = shot_map.get(request.get("shot_id"), {})
        clips.append({"asset_id": job_id, "shot_id": request.get("shot_id"),
                      "video_path": result["output_uri"],
                      "expected_subjects": [{"subject_id": character_id, "category": "character",
                          "reference_paths": [reference_map[character_id]]}
                          for character_id in shot.get("continuity", {}).get("character_ids", [])
                          if character_id in reference_map]})
    return {"schema_version": "1.0.0", "clips": clips,
            "notes": ["Only successful localized clips are included.",
                      "Expected subject IDs come from storyboard metadata, not recognition."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a local clip manifest for temporal and semantic video analysis.")
    parser.add_argument("video_manifest", type=Path)
    parser.add_argument("shots", type=Path)
    parser.add_argument("--reference-assets", type=Path, help="Optional reference bridge manifest with local approved portrait paths")
    parser.add_argument("--output", type=Path, default=Path("build/video_analysis_manifest.json"))
    args = parser.parse_args()
    manifest = json.loads(args.video_manifest.read_text(encoding="utf-8"))
    shots = json.loads(args.shots.read_text(encoding="utf-8"))
    refs = json.loads(args.reference_assets.read_text(encoding="utf-8")) if args.reference_assets else None
    result = build_video_analysis_manifest(manifest, shots, refs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Prepared {len(result['clips'])} localized clip(s) for analysis.")


if __name__ == "__main__":
    main()
