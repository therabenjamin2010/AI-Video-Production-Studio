"""End-to-end screenplay -> scenes -> draft storyboard shot plan."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from storyboard.planner import build_shot_plan
from storyboard.screenplay_parser import parse_screenplay
from continuity.bible import build_bibles_and_continuity
from continuity.engine import build_continuity_report
from visuals.references import build_visual_reference_plan
from production.director import build_director_plan
from production.visual_styles import apply_visual_style, apply_style_to_reference_plan, build_visual_style, STYLE_PRESETS


def _apply_routing_override(record: dict[str, Any], override: Any, label: str) -> None:
    if not isinstance(override, dict):
        raise ValueError(f"{label} routing override must be an object")
    allowed = {"production_requirements", "reusable_3d_asset_ids"}
    unknown = set(override) - allowed
    if unknown:
        raise ValueError(f"{label} routing override has unsupported fields: {sorted(unknown)}")
    if "production_requirements" in override:
        requirements = override["production_requirements"]
        supported = {"requires_precise_3d_geometry", "requires_repeatable_camera",
                     "requires_physical_interaction", "requires_rigged_character_motion"}
        if not isinstance(requirements, dict) or set(requirements) - supported or any(
            not isinstance(value, bool) for value in requirements.values()
        ):
            raise ValueError(f"{label} production_requirements contains unsupported keys or non-boolean values")
        record["production_requirements"] = dict(requirements)
    if "reusable_3d_asset_ids" in override:
        asset_ids = override["reusable_3d_asset_ids"]
        if not isinstance(asset_ids, list) or any(not isinstance(item, str) or not item.strip() for item in asset_ids):
            raise ValueError(f"{label} reusable_3d_asset_ids must be an array of non-empty strings")
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError(f"{label} reusable_3d_asset_ids must not contain duplicates")
        record["reusable_3d_asset_ids"] = list(asset_ids)


def _apply_routing_overrides(scenes: list[dict[str, Any]], shots: list[dict[str, Any]],
                             overrides: Any) -> None:
    if overrides is None:
        return
    if not isinstance(overrides, dict) or set(overrides) - {"scenes", "shots"}:
        raise ValueError("routing overrides must contain only scenes and shots objects")
    scene_overrides = overrides.get("scenes", {})
    shot_overrides = overrides.get("shots", {})
    if not isinstance(scene_overrides, dict) or not isinstance(shot_overrides, dict):
        raise ValueError("routing override scenes and shots must be objects keyed by IDs")
    scene_index = {scene["scene_id"]: scene for scene in scenes}
    shot_index = {shot["shot_id"]: shot for shot in shots}
    unknown_scenes = set(scene_overrides) - set(scene_index)
    unknown_shots = set(shot_overrides) - set(shot_index)
    if unknown_scenes or unknown_shots:
        raise ValueError(f"routing overrides reference unknown scene IDs {sorted(unknown_scenes)} or shot IDs {sorted(unknown_shots)}")
    for scene_id, override in scene_overrides.items():
        _apply_routing_override(scene_index[scene_id], override, f"scene {scene_id}")
    for shot_id, override in shot_overrides.items():
        _apply_routing_override(shot_index[shot_id], override, f"shot {shot_id}")
def screenplay_to_storyboard(
    screenplay_text: str,
    project_id: str,
    script_id: str,
    title: str,
    default_scene_seconds: float = 30.0,
    shots_per_scene: int | None = None,
    visual_style: str = "balanced_hybrid",
    custom_style_description: str | None = None,
    style_strength: float = 1.0,
    scene_style_overrides: dict[str, str] | None = None,
    hybrid_components: list[str] | None = None,
    aspect_ratio: str = "16:9",
    routing_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Parse screenplay text and create a draft shot plan for every scene."""
    script, scenes = parse_screenplay(
        screenplay_text,
        project_id=project_id,
        script_id=script_id,
        title=title,
        default_scene_seconds=default_scene_seconds,
    )
    all_shots = []
    for scene in scenes:
        scene_overrides = (routing_overrides or {}).get("scenes", {}) if isinstance(routing_overrides, dict) else {}
        if scene["scene_id"] in scene_overrides:
            _apply_routing_override(scene, scene_overrides[scene["scene_id"]], f"scene {scene['scene_id']}")
        shots = build_shot_plan(scene, shot_count=shots_per_scene)
        scene["shot_ids"] = [shot["shot_id"] for shot in shots]
        scene["status"] = "storyboarded"
        all_shots.extend(shots)
    _apply_routing_overrides(scenes, all_shots, routing_overrides)
    bible_data = build_bibles_and_continuity(scenes, project_id)
    visual_references = build_visual_reference_plan(
        bible_data["characters"], bible_data["environments"], all_shots, project_id
    )
    director_plan = build_director_plan(scenes, all_shots)
    director_by_shot = {item["shot_id"]: item for item in director_plan["shots"]}
    for shot in all_shots:
        shot["sound"] = list(shot.get("sound", [])) + director_by_shot[shot["shot_id"]]["sound_cues"]
    style_config = build_visual_style(visual_style, custom_description=custom_style_description,
        strength=style_strength, scene_overrides=scene_style_overrides, hybrid_components=hybrid_components)
    all_shots = apply_visual_style(all_shots, style_config)
    framing = (f"Compose for a {aspect_ratio} aspect ratio. Keep important faces, props and action inside the safe frame; "
               "do not assume a landscape canvas or crop essential visual information.")
    for shot in all_shots:
        generation = shot.setdefault("generation", {})
        generation["image_prompt"] = f"{generation.get('image_prompt', '')} {framing}".strip()
        generation["video_prompt"] = f"{generation.get('video_prompt', '')} {framing}".strip()
        generation["aspect_ratio"] = aspect_ratio
    visual_references = apply_style_to_reference_plan(visual_references, style_config)
    continuity_report = build_continuity_report(
        scenes, all_shots, bible_data["characters"], bible_data["environments"]
    )
    return {"script": script, "scenes": scenes, "shots": all_shots, **bible_data,
            "visual_references": visual_references, "director_plan": director_plan,
            "visual_style": style_config, "continuity_report": continuity_report}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert a Fountain/plain-text screenplay into script, scene, and shot-plan JSON files."
    )
    parser.add_argument("screenplay", type=Path)
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--script-id", default="screenplay-v1")
    parser.add_argument("--title", default=None)
    parser.add_argument("--output-dir", type=Path, default=Path("build/storyboard"))
    parser.add_argument("--default-scene-seconds", type=float, default=30.0)
    parser.add_argument("--shots-per-scene", type=int, choices=range(1, 6), default=None)
    parser.add_argument("--visual-style", choices=[*STYLE_PRESETS.keys(), "custom"], default="balanced_hybrid")
    parser.add_argument("--custom-style-description", default=None)
    parser.add_argument("--style-strength", type=float, default=1.0)
    parser.add_argument("--aspect-ratio", default="16:9", help="Composition target, e.g. 16:9, 9:16, 1:1 or Custom (1080:1920)")
    parser.add_argument("--routing-overrides", type=Path, default=None,
                        help="Optional JSON file with per-scene/per-shot 3D routing hints")
    args = parser.parse_args()

    title = args.title or args.screenplay.stem.replace("-", " ").replace("_", " ").title()
    routing_overrides = json.loads(args.routing_overrides.read_text(encoding="utf-8")) if args.routing_overrides else None
    result = screenplay_to_storyboard(
        args.screenplay.read_text(encoding="utf-8"),
        project_id=args.project_id,
        script_id=args.script_id,
        title=title,
        default_scene_seconds=args.default_scene_seconds,
        shots_per_scene=args.shots_per_scene,
        visual_style=args.visual_style,
        custom_style_description=args.custom_style_description,
        style_strength=args.style_strength,
        aspect_ratio=args.aspect_ratio,
        routing_overrides=routing_overrides,
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for key in ("script", "scenes", "shots", "characters", "environments", "voice_briefs", "continuity", "visual_references", "director_plan", "visual_style", "continuity_report"):
        (args.output_dir / f"{key}.json").write_text(
            json.dumps(result[key], indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    print(
        f"Created {len(result['scenes'])} scenes and {len(result['shots'])} draft shots "
        f"in {args.output_dir}"
    )


if __name__ == "__main__":
    main()
