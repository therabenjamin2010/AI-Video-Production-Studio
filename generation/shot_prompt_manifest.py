"""Export a reviewable, per-shot image prompt manifest from storyboard shots."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any


def build_shot_prompt_manifest(document: Any, width: int = 1024, height: int = 576) -> dict[str, Any]:
    shots = document.get("shots") if isinstance(document, dict) else document
    if not isinstance(shots, list):
        raise ValueError("shots input must be a list or contain a shots list")
    if not 64 <= width <= 4096 or not 64 <= height <= 4096:
        raise ValueError("image dimensions must be between 64 and 4096")
    records = []
    seen = set()
    projects = set()
    ratios = set()
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError("each shot must be an object")
        shot_id = shot.get("shot_id")
        if not isinstance(shot_id, str) or not shot_id.strip():
            raise ValueError("every shot needs a shot_id")
        if shot_id in seen:
            raise ValueError("duplicate shot_id: " + shot_id)
        seen.add(shot_id)
        project_id = shot.get("project_id")
        if not isinstance(project_id, str) or not project_id.strip():
            raise ValueError("every shot needs a project_id")
        projects.add(project_id)
        generation = shot.get("generation") or {}
        ratio = generation.get("aspect_ratio")
        if ratio:
            ratios.add(ratio)
        camera = shot.get("camera") or {}
        continuity = shot.get("continuity") or {}
        prompt = str(generation.get("image_prompt") or shot.get("visual_action") or "").strip()
        if not prompt:
            raise ValueError("shot " + shot_id + " has no image prompt")
        records.append({
            "shot_id": shot_id, "scene_id": shot.get("scene_id"),
            "order": shot.get("order"), "duration_seconds": shot.get("duration_seconds"),
            "prompt": prompt, "negative_prompt": str(generation.get("negative_prompt") or ""),
            "aspect_ratio": ratio, "camera": camera, "continuity": continuity,
            "reference_asset_ids": list(generation.get("reference_asset_ids") or []),
            "seed": generation.get("seed"),
        })
    if len(projects) > 1:
        raise ValueError("all shots must belong to one project")
    if len(ratios) > 1:
        raise ValueError("all shots must use one aspect ratio")
    return {
        "schema_version": "1.0.0",
        "project_id": next(iter(projects), None),
        "aspect_ratio": next(iter(ratios), None),
        "image_dimensions": {"width": width, "height": height},
        "shot_count": len(records),
        "shots": records,
        "generation_started": False,
        "notes": ["Prompt export only. No model was loaded and no images were generated.",
                  "Review prompts and continuity references before starting image generation."],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Export reviewable image prompts from storyboard shots.")
    parser.add_argument("shots", type=Path)
    parser.add_argument("--width", type=int, default=1024)
    parser.add_argument("--height", type=int, default=576)
    parser.add_argument("--output", type=Path, default=Path("build/shot_prompt_manifest.json"))
    args = parser.parse_args()
    result = build_shot_prompt_manifest(json.loads(args.shots.read_text(encoding="utf-8")),
                                         args.width, args.height)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Exported prompts for " + str(result["shot_count"]) + " shot(s); no generation started.")


if __name__ == "__main__":
    main()
