"""Build draft character/environment bibles and a continuity ledger.

This is deterministic metadata extraction, not visual recognition or an LLM.
It intentionally leaves unknown appearance/environment details blank for review.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


def _display_name(character_id: str) -> str:
    return " ".join(part.capitalize() for part in character_id.replace("_", "-").split("-"))


def build_bibles_and_continuity(scenes: list[dict[str, Any]], project_id: str) -> dict[str, Any]:
    if not scenes:
        raise ValueError("At least one scene is required")

    character_scenes: dict[str, list[str]] = {}
    location_scenes: dict[str, list[dict[str, Any]]] = {}
    dialogue_counts: dict[str, int] = {}

    for scene in scenes:
        scene_id = scene["scene_id"]
        location_id = scene.get("location_id") or "unspecified-location"
        location_scenes.setdefault(location_id, []).append(scene)
        for character_id in scene.get("character_ids", []):
            character_scenes.setdefault(character_id, []).append(scene_id)
        for block in scene.get("dialogue_blocks", []):
            cid = block.get("character_id")
            if cid:
                dialogue_counts[cid] = dialogue_counts.get(cid, 0) + 1

    characters = []
    for character_id, scene_ids in sorted(character_scenes.items()):
        characters.append({
            "schema_version": "1.0.0",
            "character_id": character_id,
            "project_id": project_id,
            "display_name": _display_name(character_id),
            "aliases": [],
            "role": "unknown",
            "story_description": "To be completed during character-bible review.",
            "personality_traits": [],
            "visual_identity": {
                "reference_prompt": f"Create a consistent fictional character reference for {_display_name(character_id)}. Appearance details require director approval.",
                "age_appearance": "",
                "build": "",
                "face": "",
                "hair": "",
                "wardrobe_baseline": "",
                "color_palette": [],
                "locked_attributes": [],
                "reference_asset_ids": [],
            },
            "voice_profile_id": f"voice-{character_id}",
            "continuity_rules": ["Preserve approved face, hair, body proportions, wardrobe state, and distinguishing features across scenes."],
            "first_appearance_scene_id": scene_ids[0],
            "status": "needs_review",
            "notes": f"Appears in {len(scene_ids)} scene(s); {dialogue_counts.get(character_id, 0)} dialogue block(s).",
        })

    environments = []
    for location_id, location_scene_list in sorted(location_scenes.items()):
        first = location_scene_list[0]
        environments.append({
            "schema_version": "1.0.0",
            "location_id": location_id,
            "project_id": project_id,
            "display_name": _display_name(location_id),
            "environment_identity": {
                "reference_prompt": f"Create a consistent environment reference for {_display_name(location_id)}. Architectural and set details require production-design review.",
                "interior_exterior": first.get("interior_exterior", "unspecified"),
                "architecture": "",
                "layout": "",
                "materials": [],
                "lighting_baseline": "",
                "color_palette": [],
                "weather_baseline": "",
                "locked_attributes": [],
                "reference_asset_ids": [],
            },
            "scene_ids": [s["scene_id"] for s in location_scene_list],
            "continuity_rules": ["Preserve geography, entrances/exits, key props, set dressing, and lighting logic unless the script specifies a change."],
            "status": "needs_review",
            "notes": "Environment details are intentionally unfilled rather than hallucinated from a slugline.",
        })

    checks = []
    known_characters = set(character_scenes)
    known_locations = set(location_scenes)
    scene_entries = []
    for scene in scenes:
        scene_id = scene["scene_id"]
        missing = sorted(set(scene.get("character_ids", [])) - known_characters)
        checks.append({
            "check_id": f"{scene_id}-character-references",
            "status": "fail" if missing else "pass",
            "message": f"Unknown character references: {', '.join(missing)}" if missing else "All scene character references resolve to character bible entries.",
            "scene_id": scene_id,
        })
        location_id = scene.get("location_id") or "unspecified-location"
        checks.append({
            "check_id": f"{scene_id}-location-reference",
            "status": "fail" if location_id not in known_locations else "pass",
            "message": "Scene location resolves to an environment bible entry." if location_id in known_locations else "Scene location is missing from the environment bible.",
            "scene_id": scene_id,
        })
        scene_entries.append({
            "scene_id": scene_id,
            "scene_number": scene.get("scene_number", 0),
            "character_ids": scene.get("character_ids", []),
            "location_id": location_id,
            "time_of_day": scene.get("time_of_day", "unspecified"),
            "continuity_notes": scene.get("continuity_notes", []),
            "dialogue_line_count": len(scene.get("dialogue_blocks", [])),
        })

    voice_briefs = []
    for character in characters:
        cid = character["character_id"]
        voice_briefs.append({
            "schema_version": "1.0.0",
            "voice_profile_id": character["voice_profile_id"],
            "project_id": project_id,
            "character_id": cid,
            "voice_mode": "designed_synthetic_voice",
            "provider": "unassigned",
            "model_name": "unassigned",
            "model_version": "unassigned",
            "voice_id": "",
            "voice_description": "To be auditioned and approved. Define accent, pitch, timbre, cadence, perceived vocal age, and emotional range.",
            "language": "en",
            "accent": "unspecified",
            "age_quality": "unspecified",
            "pitch": "unspecified",
            "timbre": "unspecified",
            "delivery_style": "unspecified",
            "speaking_rate": 1.0,
            "stability_settings": {},
            "reference_permission": "not_applicable",
            "consistency": {"reuse_voice_id": True, "reuse_settings": True, "cross_scene_match": True},
            "status": "draft",
            "notes": "Voice audition and synthesis require a configured TTS adapter; no voice has been generated or approved.",
        })

    return {
        "characters": characters,
        "environments": environments,
        "voice_briefs": voice_briefs,
        "continuity": {
            "schema_version": "1.0.0",
            "project_id": project_id,
            "character_ids": sorted(known_characters),
            "location_ids": sorted(known_locations),
            "scene_entries": scene_entries,
            "checks": checks,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build character/environment bibles and continuity ledger from scenes.json.")
    parser.add_argument("scenes_json", type=Path)
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("build/continuity"))
    args = parser.parse_args()
    scenes = json.loads(args.scenes_json.read_text(encoding="utf-8"))
    result = build_bibles_and_continuity(scenes, args.project_id)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for key in ("characters", "environments", "voice_briefs", "continuity"):
        (args.output_dir / f"{key}.json").write_text(
            json.dumps(result[key], indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    print(f"Created {len(result['characters'])} character profiles, {len(result['environments'])} environment profiles, and continuity ledger.")


if __name__ == "__main__":
    main()
