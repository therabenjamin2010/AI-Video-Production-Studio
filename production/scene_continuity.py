"""Renderer-neutral scene continuity locks and per-shot handoff contexts.

This is a metadata contract, not a claim of pixel-identical output across renderers.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any


def _mapping(value: Any, label: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    return value


def _ids(value: Any, label: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"{label} must be an array of non-empty strings")
    if len(value) != len(set(value)):
        raise ValueError(f"{label} contains duplicate IDs")
    return list(value)


def build_scene_continuity(shots_document: Any, *, width: int | None = None,
                           height: int | None = None, fps: int | None = None) -> dict[str, Any]:
    """Build ordered scene locks and per-shot contexts from the canonical storyboard."""
    if isinstance(shots_document, dict):
        shots = shots_document.get("shots")
        scenes = shots_document.get("scenes", [])
        project_id = shots_document.get("project_id")
        project_style = shots_document.get("visual_style")
    else:
        shots, scenes, project_id, project_style = shots_document, [], None, None
    if not isinstance(shots, list) or not shots:
        raise ValueError("continuity input must contain a non-empty shots array")
    if not isinstance(scenes, list):
        raise ValueError("scenes must be an array")
    scene_records = {}
    for scene in scenes:
        if not isinstance(scene, dict) or not isinstance(scene.get("scene_id"), str):
            raise ValueError("each scene record must contain scene_id")
        scene_id = scene["scene_id"]
        if scene_id in scene_records:
            raise ValueError(f"duplicate scene_id: {scene_id}")
        scene_records[scene_id] = scene

    grouped: dict[str, list[dict[str, Any]]] = {}
    seen = set()
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError("each shot must be an object")
        shot_id, scene_id = shot.get("shot_id"), shot.get("scene_id")
        if not isinstance(shot_id, str) or not shot_id.strip() or shot_id in seen:
            raise ValueError("every shot must have a unique non-empty shot_id")
        if not isinstance(scene_id, str) or not scene_id.strip():
            raise ValueError(f"shot {shot_id} requires a non-empty scene_id")
        if project_id and shot.get("project_id") not in (None, project_id):
            raise ValueError(f"shot {shot_id} belongs to a different project")
        duration = shot.get("duration_seconds", 5.0)
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0:
            raise ValueError(f"shot {shot_id} has invalid duration_seconds")
        continuity = _mapping(shot.get("continuity"), f"{shot_id}.continuity")
        _ids(continuity.get("character_ids", []), f"{shot_id}.continuity.character_ids")
        seen.add(shot_id)
        grouped.setdefault(scene_id, []).append(shot)

    scene_contexts, shot_contexts = [], {}
    for scene_id, ordered in grouped.items():
        scene = scene_records.get(scene_id, {})
        scene_lock = _mapping(scene.get("continuity"), f"{scene_id}.continuity")
        scene_characters = []
        locations = []
        styles, lighting_values, palettes = [], [], []
        for shot in ordered:
            lock = _mapping(shot.get("continuity"), f"{shot['shot_id']}.continuity")
            for character_id in _ids(lock.get("character_ids", []), f"{shot['shot_id']}.continuity.character_ids"):
                if character_id not in scene_characters:
                    scene_characters.append(character_id)
            location = lock.get("location_id") or scene.get("location_id")
            if location:
                if not isinstance(location, str) or not location.strip():
                    raise ValueError(f"shot {shot['shot_id']} has invalid location_id")
                locations.append(location)
            style = shot.get("visual_style") or scene.get("visual_style") or project_style
            if style and style not in styles:
                styles.append(style)
            light = shot.get("lighting") or lock.get("lighting") or scene.get("lighting") or scene_lock.get("lighting")
            if light and light not in lighting_values:
                lighting_values.append(light)
            palette = shot.get("color_palette") or lock.get("color_palette") or scene.get("color_palette")
            if palette and palette not in palettes:
                palettes.append(palette)
        unique_locations = list(dict.fromkeys(locations))
        if len(unique_locations) > 1:
            raise ValueError(f"scene {scene_id} has conflicting environment/location IDs: {unique_locations}")
        if len(styles) > 1:
            raise ValueError(f"scene {scene_id} has conflicting visual styles: {styles}")
        if len(lighting_values) > 1:
            raise ValueError(f"scene {scene_id} has conflicting scene lighting locks")
        if len(palettes) > 1:
            raise ValueError(f"scene {scene_id} has conflicting color-palette locks")
        scene_lock_record = {
            "scene_id": scene_id,
            "character_ids": scene_characters,
            "environment_id": unique_locations[0] if unique_locations else None,
            "lighting": lighting_values[0] if lighting_values else None,
            "visual_style": styles[0] if styles else None,
            "color_palette": palettes[0] if palettes else None,
            "width": width, "height": height, "fps": fps,
            "shot_ids": [shot["shot_id"] for shot in ordered],
            "duration_seconds": sum(float(shot.get("duration_seconds", 5.0)) for shot in ordered),
        }
        digest = hashlib.sha256(json.dumps(scene_lock_record, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        scene_lock_record["continuity_fingerprint"] = digest
        scene_contexts.append(scene_lock_record)
        for index, shot in enumerate(ordered):
            camera = _mapping(shot.get("camera"), f"{shot['shot_id']}.camera")
            shot_contexts[shot["shot_id"]] = {
                **scene_lock_record,
                "shot_id": shot["shot_id"],
                "shot_index": index,
                "shot_count": len(ordered),
                "previous_shot_id": ordered[index - 1]["shot_id"] if index else None,
                "next_shot_id": ordered[index + 1]["shot_id"] if index + 1 < len(ordered) else None,
                "shot_duration_seconds": float(shot.get("duration_seconds", 5.0)),
                "camera": camera,
                "shot_continuity": _mapping(shot.get("continuity"), f"{shot['shot_id']}.continuity"),
            }
    return {
        "schema_version": "1.0.0",
        "manifest_type": "scene_continuity",
        "project_id": project_id,
        "scene_count": len(scene_contexts),
        "shot_count": len(shot_contexts),
        "scenes": scene_contexts,
        "shots": shot_contexts,
        "limitations": [
            "Continuity metadata and reference selection only; it does not guarantee pixel-identical faces, geometry, lighting or motion across generative engines.",
            "Pixel-level visual continuity requires rendered-frame inspection and is not performed by this manifest builder.",
            "Engine adapters may apply only the conditioning controls they explicitly support."
        ],
    }


def apply_scene_continuity(shots_document: Any, *, width: int | None = None,
                           height: int | None = None, fps: int | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return a copied shots document enriched with immutable per-shot contexts."""
    manifest = build_scene_continuity(shots_document, width=width, height=height, fps=fps)
    source = shots_document if isinstance(shots_document, dict) else {"shots": shots_document}
    enriched = dict(source)
    enriched["shots"] = []
    for shot in source["shots"]:
        item = dict(shot)
        item["continuity_context"] = manifest["shots"][shot["shot_id"]]
        enriched["shots"].append(item)
    return enriched, manifest

def main() -> None:
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser(description="Build renderer-neutral scene continuity locks.")
    parser.add_argument("shots", type=Path)
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--fps", type=int)
    parser.add_argument("--output", type=Path, default=Path("build/scene_continuity_manifest.json"))
    args = parser.parse_args()
    document = json.loads(args.shots.read_text(encoding="utf-8"))
    manifest = build_scene_continuity(document, width=args.width, height=args.height, fps=args.fps)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    print(f"Prepared continuity locks for {manifest['scene_count']} scene(s) and {manifest['shot_count']} shot(s).")


if __name__ == "__main__":
    main()
