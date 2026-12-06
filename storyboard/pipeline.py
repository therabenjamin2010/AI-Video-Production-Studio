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
        shots = build_shot_plan(scene, shot_count=shots_per_scene)
        scene["shot_ids"] = [shot["shot_id"] for shot in shots]
        scene["status"] = "storyboarded"
        all_shots.extend(shots)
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
    args = parser.parse_args()

    title = args.title or args.screenplay.stem.replace("-", " ").replace("_", " ").title()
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
