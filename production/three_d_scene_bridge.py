"""Build a renderer-neutral 3D manifest from the existing scene-to-shot package.

The production package remains the source of truth. Blender and the browser
viewer consume this derived manifest; neither maintains a parallel screenplay,
shot list, or identity registry.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def _safe_id(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise ValueError("project_id must use 1-64 safe letters, numbers, underscores or hyphens")
    return value


def _project_path(root: Path, value: str, field: str) -> Path:
    if not isinstance(value, str) or not value.strip() or Path(value).is_absolute():
        raise ValueError(f"{field} must be a non-empty project-relative path")
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"{field} escapes the project root")
    return path


def _load_glb_assets(root: Path, project_id: str, asset_manifest_file: str) -> list[dict[str, Any]]:
    path = _project_path(root, asset_manifest_file, "asset_manifest_file")
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    records = data.get("assets") if isinstance(data, dict) else data
    if not isinstance(records, list):
        raise ValueError("3D asset manifest must contain an assets array")
    assets = []
    seen = set()
    for record in records:
        if not isinstance(record, dict) or record.get("asset_type") != "3d_scene":
            continue
        if record.get("project_id", project_id) != project_id:
            raise ValueError("3D asset project_id does not match the requested project")
        if record.get("status") not in {"available", "approved"}:
            continue
        asset_id = record.get("asset_id")
        uri = record.get("uri")
        if not isinstance(asset_id, str) or not asset_id or asset_id in seen:
            raise ValueError("3D assets require unique, non-empty asset_id values")
        if not isinstance(uri, str) or not uri.strip() or Path(uri).is_absolute():
            raise ValueError(f"3D asset {asset_id} needs a project-relative GLB uri")
        asset_path = _project_path(root, uri, "3D asset uri")
        if (asset_path.suffix.lower() != ".glb" or not asset_path.is_file()
                or asset_path.stat().st_size > 512 * 1024 * 1024):
            raise ValueError(f"3D asset {asset_id} must reference an existing .glb file no larger than 512 MiB")
        with asset_path.open("rb") as stream:
            header = stream.read(12)
        if len(header) < 12 or header[:4] != b"glTF" or int.from_bytes(header[4:8], "little") != 2:
            raise ValueError(f"3D asset {asset_id} is not a valid GLB 2.0 container")
        preferred_engine = record.get("preferred_engine", "blender")
        if preferred_engine not in {"blender", "threejs"}:
            raise ValueError(f"3D asset {asset_id} preferred_engine must be blender or threejs")
        seen.add(asset_id)
        assets.append({
            "asset_id": asset_id,
            "project_id": project_id,
            "uri": str(asset_path.relative_to(root)),
            "scene_id": record.get("scene_id"),
            "shot_id": record.get("shot_id"),
            "status": record["status"],
            "preferred_engine": preferred_engine,
            "mime_type": "model/gltf-binary",
        })
    return assets


def build_three_d_scene_manifest(root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Create one shared Blender/Three.js view of an existing production package.

    This function only prepares metadata. It does not launch Blender, download
    assets, render frames, or submit AI generation jobs.
    """
    root = root.resolve()
    project_id = _safe_id(payload.get("project_id"))
    package_file = payload.get(
        "production_package_file",
        f"build/scene-to-shot/{project_id}/production_package.json",
    )
    package_path = _project_path(root, package_file, "production_package_file")
    if not package_path.is_file():
        raise FileNotFoundError(f"production package not found: {package_file}")
    package = json.loads(package_path.read_text(encoding="utf-8"))
    if not isinstance(package, dict):
        raise ValueError("production package must contain a JSON object")
    package_project = package.get("project", {}).get("project_id")
    if package_project != project_id:
        raise ValueError("production package project_id does not match the requested project")

    scenes = package.get("scenes")
    shots = package.get("shots")
    timeline = package.get("shot_timeline", [])
    if not isinstance(scenes, list) or not isinstance(shots, list) or not isinstance(timeline, list):
        raise ValueError("production package must contain scenes, shots, and shot_timeline arrays")

    scene_by_id = {}
    for scene in scenes:
        if not isinstance(scene, dict) or not isinstance(scene.get("scene_id"), str):
            raise ValueError("every scene must have a scene_id")
        scene_id = scene["scene_id"]
        if scene_id in scene_by_id:
            raise ValueError(f"duplicate scene_id: {scene_id}")
        scene_by_id[scene_id] = scene

    timeline_by_shot = {}
    for item in timeline:
        if not isinstance(item, dict) or not isinstance(item.get("shot_id"), str):
            raise ValueError("every timeline item must have a shot_id")
        if item["shot_id"] in timeline_by_shot:
            raise ValueError(f"duplicate timeline shot_id: {item['shot_id']}")
        timeline_by_shot[item["shot_id"]] = item

    normalized_shots = []
    seen_shots = set()
    for shot in shots:
        if not isinstance(shot, dict) or not isinstance(shot.get("shot_id"), str):
            raise ValueError("every shot must have a shot_id")
        shot_id = shot["shot_id"]
        if shot_id in seen_shots:
            raise ValueError(f"duplicate shot_id: {shot_id}")
        seen_shots.add(shot_id)
        scene_id = shot.get("scene_id")
        if scene_id not in scene_by_id:
            raise ValueError(f"shot {shot_id} references unknown scene_id {scene_id!r}")
        generation = shot.get("generation") if isinstance(shot.get("generation"), dict) else {}
        timing = timeline_by_shot.get(shot_id, {})
        normalized_shots.append({
            "shot_id": shot_id,
            "scene_id": scene_id,
            "order": shot.get("order", timing.get("order", 0)),
            "duration_seconds": shot.get("duration_seconds", timing.get("duration_seconds")),
            "start_seconds": timing.get("start_seconds"),
            "fps": generation.get("fps", package.get("project", {}).get("fps", 24)),
            "width": generation.get("video_width", package.get("project", {}).get("canvas", {}).get("video", {}).get("width")),
            "height": generation.get("video_height", package.get("project", {}).get("canvas", {}).get("video", {}).get("height")),
            "prompt": generation.get("video_prompt", ""),
            "negative_prompt": generation.get("negative_prompt", ""),
            "camera": shot.get("camera", generation.get("camera", {})),
            "reference_asset_ids": list(generation.get("reference_asset_ids", [])),
            "status": "planned",
        })

    normalized_scenes = []
    for scene_id, scene in scene_by_id.items():
        normalized_scenes.append({
            "scene_id": scene_id,
            "scene_number": scene.get("scene_number"),
            "slugline": scene.get("slugline", ""),
            "summary": scene.get("summary", ""),
            "location_id": scene.get("location_id"),
            "time_of_day": scene.get("time_of_day"),
            "character_ids": list(scene.get("character_ids", [])),
            "continuity_notes": list(scene.get("continuity_notes", [])),
            "shot_ids": [shot["shot_id"] for shot in normalized_shots if shot["scene_id"] == scene_id],
        })

    asset_manifest_file = payload.get(
        "asset_manifest_file", f"build/three-d/{project_id}/assets.json"
    )
    assets = _load_glb_assets(root, project_id, asset_manifest_file)

    manifest = {
        "schema_version": "1.0.0",
        "project_id": project_id,
        "source_package": str(package_path.relative_to(root)),
        "visual_style": package.get("visual_style", package.get("project", {}).get("visual_style", {})),
        "fps": package.get("project", {}).get("fps", 24),
        "aspect_ratio": package.get("project", {}).get("aspect_ratio", "16:9"),
        "scenes": normalized_scenes,
        "shots": normalized_shots,
        "assets": assets,
        "engine_handoff": {
            "blender": {"enabled": True, "mode": "headless_optional", "render_requested": False},
            "threejs": {"enabled": True, "preview_only": False, "final_shot_rendering": True,
                        "renderer": "browser_webgl", "version": "0.170.0"},
            "source_of_truth": "existing_scene_to_shot_production_package",
            "human_review_required": True,
        },
        "generation_started": False,
        "render_started": False,
    }
    output_dir = _project_path(root, f"build/three-d/{project_id}", "output directory")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_file = output_dir / "scene_manifest.json"
    output_file.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "status": "manifest_prepared_review_required",
        "project_id": project_id,
        "scene_count": len(normalized_scenes),
        "shot_count": len(normalized_shots),
        "asset_count": len(assets),
        "manifest_file": str(output_file.relative_to(root)),
        "generation_started": False,
        "render_started": False,
        "manifest": manifest,
    }


def register_three_d_asset(root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Register an existing, validated GLB file against an existing production package."""
    root = root.resolve()
    project_id = _safe_id(payload.get("project_id"))
    asset_id = payload.get("asset_id")
    if not isinstance(asset_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", asset_id):
        raise ValueError("asset_id must use 1-96 safe letters, numbers, underscores or hyphens")
    uri = payload.get("uri")
    asset_path = _project_path(root, uri, "GLB asset uri")
    if asset_path.suffix.lower() != ".glb" or not asset_path.is_file():
        raise ValueError("GLB asset uri must point to an existing .glb file inside the Studio root")
    if asset_path.stat().st_size > 512 * 1024 * 1024:
        raise ValueError("GLB asset exceeds the 512 MiB registration limit")
    with asset_path.open("rb") as stream:
        header = stream.read(12)
    if len(header) < 12 or header[:4] != b"glTF" or int.from_bytes(header[4:8], "little") != 2:
        raise ValueError("asset is not a valid GLB 2.0 container")
    package_path = _project_path(root, f"build/scene-to-shot/{project_id}/production_package.json", "production package")
    if not package_path.is_file():
        raise FileNotFoundError("create the scene-to-shot production package before registering 3D assets")
    package = json.loads(package_path.read_text(encoding="utf-8"))
    if not isinstance(package, dict) or package.get("project", {}).get("project_id") != project_id:
        raise ValueError("production package project_id does not match")
    scene_id = payload.get("scene_id") or None
    shot_id = payload.get("shot_id") or None
    if scene_id is not None and not isinstance(scene_id, str):
        raise ValueError("scene_id must be a string when supplied")
    if shot_id is not None and not isinstance(shot_id, str):
        raise ValueError("shot_id must be a string when supplied")
    scene_ids = {item.get("scene_id") for item in package.get("scenes", []) if isinstance(item, dict)}
    shot_map = {item.get("shot_id"): item.get("scene_id") for item in package.get("shots", []) if isinstance(item, dict)}
    if scene_id and scene_id not in scene_ids:
        raise ValueError("scene_id is not present in the production package")
    if shot_id and shot_id not in shot_map:
        raise ValueError("shot_id is not present in the production package")
    if shot_id and scene_id and shot_map[shot_id] != scene_id:
        raise ValueError("shot_id does not belong to the selected scene_id")
    if shot_id and not scene_id:
        scene_id = shot_map[shot_id]
    status = payload.get("status", "available")
    if not isinstance(status, str) or status not in {"available", "approved"}:
        raise ValueError("asset status must be available or approved")
    preferred_engine = payload.get("preferred_engine", "blender")
    if preferred_engine not in {"blender", "threejs"}:
        raise ValueError("preferred_engine must be blender or threejs")
    registry_path = _project_path(root, f"build/three-d/{project_id}/assets.json", "asset registry")
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    if registry_path.is_file():
        data = json.loads(registry_path.read_text(encoding="utf-8"))
        records = data.get("assets") if isinstance(data, dict) else None
        if not isinstance(records, list):
            raise ValueError("existing 3D asset registry must contain an assets array")
    else:
        records = []
    if any(isinstance(item, dict) and item.get("asset_id") == asset_id for item in records):
        raise ValueError(f"asset_id already exists in this project: {asset_id}")
    record = {
        "asset_id": asset_id,
        "project_id": project_id,
        "asset_type": "3d_scene",
        "status": status,
        "preferred_engine": preferred_engine,
        "uri": str(asset_path.relative_to(root)),
        "scene_id": scene_id,
        "shot_id": shot_id,
    }
    records.append(record)
    temporary = registry_path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps({"assets": records}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(registry_path)
    return {"status": "registered", "asset": record,
            "asset_count": len(records), "registry_file": str(registry_path.relative_to(root))}
