"""Create a first-pass shot plan from a structured scene record.

This module is deliberately deterministic and dependency-free. It provides a
testable scaffold before any LLM or image/video generation backend is added.
The generated prompts are planning drafts, not finished production prompts.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


SHOT_PATTERNS = (
    {
        "purpose": "Establish the scene geography and atmosphere.",
        "shot_size": "wide",
        "angle": "eye_level",
        "movement": "static",
        "template": "Establish {location} and show the spatial relationship of the characters. Scene context: {summary}",
    },
    {
        "purpose": "Show the principal character performing the scene action.",
        "shot_size": "medium",
        "angle": "eye_level",
        "movement": "tracking",
        "template": "Show {characters} carrying out the key action: {action}. Scene context: {summary}",
    },
    {
        "purpose": "Emphasize an important detail, object, or emotional beat.",
        "shot_size": "close_up",
        "angle": "eye_level",
        "movement": "static",
        "template": "Capture a meaningful close detail connected to this beat: {action}. Preserve the established scene continuity.",
    },
    {
        "purpose": "Capture the reaction or emotional consequence.",
        "shot_size": "medium_close_up",
        "angle": "eye_level",
        "movement": "slow_dolly_in",
        "template": "Show the reaction of {characters} to the scene development. Emotional context: {summary}",
    },
    {
        "purpose": "Provide a visual transition or closing beat.",
        "shot_size": "wide",
        "angle": "high",
        "movement": "slow_dolly_out",
        "template": "End the scene with a clear visual transition based on: {summary}. Maintain location and character continuity.",
    },
)


def _slug(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return value or "scene"


def _duration_allocation(total: float, count: int) -> list[float]:
    # Keep all shots positive and distribute rounding remainder to the last shot.
    base = round(total / count, 2)
    durations = [base] * count
    durations[-1] = round(total - sum(durations[:-1]), 2)
    return durations


def _camera_motion_plan(movement: str) -> dict[str, Any]:
    """Describe a normalized camera move without inventing scene-space coordinates."""
    if movement == "dolly_in":
        return {"type": "dolly", "subject_lock": True, "keyframes": [
            {"progress": 0.0, "distance_scale": 1.0},
            {"progress": 0.5, "distance_scale": 0.93},
            {"progress": 1.0, "distance_scale": 0.86},
        ]}
    if movement == "dolly_out":
        return {"type": "dolly", "subject_lock": True, "keyframes": [
            {"progress": 0.0, "distance_scale": 0.86},
            {"progress": 0.5, "distance_scale": 0.93},
            {"progress": 1.0, "distance_scale": 1.0},
        ]}
    if movement == "tracking":
        return {"type": "tracking", "subject_lock": True,
                "path_source": "tracked_subject_motion", "keyframes": []}
    return {"type": "static", "subject_lock": False,
            "path_source": "fixed_camera", "keyframes": []}


def build_shot_plan(scene: dict[str, Any], shot_count: int | None = None) -> list[dict[str, Any]]:
    """Build a draft shot list from a scene object.

    Required scene keys: project_id, scene_id, summary.
    Optional keys: action, location_id, character_ids, estimated_duration_seconds,
    production_requirements, reusable_3d_asset_ids. These structured hints are
    copied to each generated shot for conservative downstream route selection.
    """
    for key in ("project_id", "scene_id", "summary"):
        if not isinstance(scene.get(key), str) or not scene[key].strip():
            raise ValueError(f"scene.{key} must be a non-empty string")

    production_requirements = scene.get("production_requirements", {})
    if not isinstance(production_requirements, dict):
        raise ValueError("scene.production_requirements must be an object")
    supported_requirements = {"requires_precise_3d_geometry", "requires_repeatable_camera",
                              "requires_physical_interaction", "requires_rigged_character_motion"}
    if set(production_requirements) - supported_requirements or any(
        not isinstance(value, bool) for value in production_requirements.values()
    ):
        raise ValueError("scene.production_requirements contains unsupported keys or non-boolean values")
    reusable_3d_asset_ids = scene.get("reusable_3d_asset_ids", [])
    if not isinstance(reusable_3d_asset_ids, list) or any(
        not isinstance(item, str) or not item.strip() for item in reusable_3d_asset_ids
    ) or len(reusable_3d_asset_ids) != len(set(reusable_3d_asset_ids)):
        raise ValueError("scene.reusable_3d_asset_ids must contain unique non-empty strings")

    total = float(scene.get("estimated_duration_seconds", 30))
    if total <= 0:
        raise ValueError("estimated_duration_seconds must be greater than zero")

    if shot_count is None:
        shot_count = max(3, min(5, round(total / 8)))
    if not isinstance(shot_count, int) or not 1 <= shot_count <= len(SHOT_PATTERNS):
        raise ValueError("shot_count must be an integer from 1 to 5")

    summary = scene["summary"].strip()
    action = str(scene.get("action") or summary).strip()
    location = str(scene.get("location_id") or "the established location")
    character_ids = scene.get("character_ids") or []
    characters = ", ".join(character_ids) if character_ids else "the principal subject"
    durations = _duration_allocation(total, shot_count)
    scene_slug = _slug(scene["scene_id"])

    shots = []
    for index, pattern in enumerate(SHOT_PATTERNS[:shot_count]):
        visual_action = pattern["template"].format(
            location=location,
            summary=summary,
            action=action,
            characters=characters,
        )
        shot_id = f"{scene_slug}-shot-{index + 1:02d}"
        shots.append({
            "schema_version": "1.0.0",
            "shot_id": shot_id,
            "project_id": scene["project_id"],
            "scene_id": scene["scene_id"],
            "order": index + 1,
            "purpose": pattern["purpose"],
            "duration_seconds": durations[index],
            "visual_action": visual_action,
            "camera": {
                "shot_size": pattern["shot_size"],
                "angle": pattern["angle"],
                "movement": "dolly_in" if pattern["movement"] == "slow_dolly_in" else (
                    "dolly_out" if pattern["movement"] == "slow_dolly_out" else pattern["movement"]
                ),
                "composition": "Keep screen direction and eyelines consistent across adjacent shots.",
                "motion_plan": _camera_motion_plan(
                    "dolly_in" if pattern["movement"] == "slow_dolly_in" else (
                        "dolly_out" if pattern["movement"] == "slow_dolly_out" else pattern["movement"]
                    )
                ),
            },
            "continuity": {
                "character_ids": character_ids,
                **({"location_id": scene["location_id"]} if scene.get("location_id") else {}),
            },
            "production_requirements": dict(production_requirements),
            "reusable_3d_asset_ids": list(reusable_3d_asset_ids),
            "generation": {
                "image_prompt": (
                    f"Cinematic storyboard frame. {visual_action} "
                    "Consistent character appearance, wardrobe, props, location, and lighting. "
                    "No text, captions, logos, or watermarks."
                ),
                "video_prompt": (
                    f"Animate this shot for {durations[index]} seconds. {visual_action} "
                    "Use physically coherent motion, preserve identity and environment continuity, "
                    "and follow the structured camera motion plan: " +
                    json.dumps(_camera_motion_plan(
                        "dolly_in" if pattern["movement"] == "slow_dolly_in" else (
                            "dolly_out" if pattern["movement"] == "slow_dolly_out" else pattern["movement"]
                        )
                    ), separators=(",", ":")) + ". Avoid sudden camera or object changes."
                ),
                "negative_prompt": "identity drift, wardrobe changes, extra limbs, distorted hands, flicker, text, watermark",
                "reference_asset_ids": [],
            },
            "status": "planned",
            "notes": "Rule-based first draft. Director/storyboard review required.",
        })
    return shots


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a draft storyboard shot plan from a scene JSON file.")
    parser.add_argument("scene_json", type=Path, help="Path to a scene JSON file")
    parser.add_argument("--shots", type=int, default=None, help="Number of shots (1-5); defaults from scene duration")
    parser.add_argument("--output", type=Path, default=None, help="Output JSON path; defaults to stdout")
    args = parser.parse_args()

    scene = json.loads(args.scene_json.read_text(encoding="utf-8"))
    plan = build_shot_plan(scene, args.shots)
    rendered = json.dumps(plan, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
