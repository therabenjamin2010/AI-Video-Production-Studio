"""Generate one storyboard keyframe image request for every shot."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from generation.comfyui import ComfyUIImageAdapter
from generation.image import ImageGenerationAdapter, ImageGenerationRequest
from generation.mock_image import MockImageAdapter
from generation.runner import run_image_generation


def build_shot_image_plan(shots_document: Any, width: int = 1024, height: int = 576,
                          reference_map: dict[str, str] | None = None) -> dict[str, Any]:
    shots = shots_document.get("shots") if isinstance(shots_document, dict) else shots_document
    if not isinstance(shots, list):
        raise ValueError("shots input must be a list or an object containing a shots list")
    reference_map = reference_map or {}
    assets, seen = [], set()
    project_id = None
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError("each shot must be an object")
        shot_id = shot.get("shot_id")
        if not isinstance(shot_id, str) or not shot_id.strip():
            raise ValueError("every shot must contain a non-empty shot_id")
        if shot_id in seen:
            raise ValueError(f"duplicate shot_id: {shot_id}")
        seen.add(shot_id)
        current_project = shot.get("project_id")
        if not isinstance(current_project, str) or not current_project.strip():
            raise ValueError(f"shot {shot_id} must contain project_id")
        if project_id is None:
            project_id = current_project
        elif project_id != current_project:
            raise ValueError("all shots in one keyframe plan must belong to the same project")
        generation = shot.get("generation", {})
        camera = shot.get("camera", {})
        continuity = shot.get("continuity", {})
        prompt = generation.get("image_prompt") or shot.get("visual_action", "")
        camera_description = ", ".join(
            str(camera.get(key, "")) for key in ("shot_size", "angle", "movement") if camera.get(key)
        )
        if camera_description:
            prompt = f"{prompt} Camera composition: {camera_description}."
        ref_filename = generation.get("reference_image_filename")
        if not ref_filename:
            for subject_id in continuity.get("character_ids", []):
                if subject_id in reference_map:
                    ref_filename = reference_map[subject_id]
                    break
            if not ref_filename and continuity.get("location_id") in reference_map:
                ref_filename = reference_map[continuity["location_id"]]
        assets.append({
            "asset_id": f"keyframe-{shot_id}",
            "subject_type": "shot",
            "subject_id": shot_id,
            "prompt": prompt,
            "negative_prompt": generation.get("negative_prompt", ""),
            "input_reference_asset_ids": list(generation.get("reference_asset_ids", [])),
            "reference_image_filename": ref_filename,
            "consistency_profile_id": generation.get("consistency_profile_id"),
        })
    return {"project_id": project_id or "empty-project", "assets": assets}


def run_shot_image_generation(shots_document: Any, adapter: ImageGenerationAdapter,
                              width: int = 1024, height: int = 576,
                              reference_map: dict[str, str] | None = None) -> dict[str, Any]:
    plan = build_shot_image_plan(shots_document, width, height, reference_map)
    return run_image_generation(plan, adapter, width, height)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate one still keyframe per storyboard shot.")
    parser.add_argument("shots", type=Path)
    parser.add_argument("--backend", choices=("mock", "comfyui"), default="mock")
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--checkpoint", default="")
    parser.add_argument("--steps", type=int, default=24)
    parser.add_argument("--cfg", type=float, default=7.0)
    parser.add_argument("--width", type=int, default=1024)
    parser.add_argument("--height", type=int, default=576)
    parser.add_argument("--reference-map", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/keyframe_manifest.json"))
    args = parser.parse_args()
    shots = json.loads(args.shots.read_text(encoding="utf-8"))
    reference_doc = json.loads(args.reference_map.read_text(encoding="utf-8")) if args.reference_map else None
    reference_map = reference_doc.get("reference_map", reference_doc) if reference_doc else None
    adapter: ImageGenerationAdapter = MockImageAdapter() if args.backend == "mock" else ComfyUIImageAdapter(
        server=args.server, checkpoint=args.checkpoint, steps=args.steps, cfg=args.cfg
    )
    manifest = run_shot_image_generation(
        shots, adapter, args.width, args.height, reference_map
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Processed {manifest['request_count']} shot keyframe(s) using {adapter.name}.")


if __name__ == "__main__":
    main()
