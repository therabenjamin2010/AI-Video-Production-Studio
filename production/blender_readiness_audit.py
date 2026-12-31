"""Read-only Blender/GLB readiness audit for a production project.

This audit never installs software, downloads assets, renders, or starts AI jobs.
It inspects the project's source records and reports the exact missing prerequisites.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any


def _read_json(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Missing {label}: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{label} must contain a JSON object")
    return value


def _safe_project_file(root: Path, value: str, label: str) -> Path:
    candidate = (root / value).resolve()
    if not candidate.is_relative_to(root.resolve()):
        raise ValueError(f"{label} escapes project root")
    return candidate


def _glb_check(path: Path) -> tuple[bool, str]:
    if path.suffix.lower() != ".glb" or not path.is_file():
        return False, "missing_or_not_glb"
    if path.stat().st_size > 512 * 1024 * 1024:
        return False, "exceeds_512_mib"
    with path.open("rb") as stream:
        header = stream.read(12)
    if len(header) < 12 or header[:4] != b"glTF" or int.from_bytes(header[4:8], "little") != 2:
        return False, "invalid_glb_2_container"
    declared_length = int.from_bytes(header[8:12], "little")
    if declared_length != path.stat().st_size:
        return False, "glb_length_mismatch"
    return True, "valid_glb_2_container"


def audit_blender_readiness(root: Path, project_id: str, blender_executable: str | None = None) -> dict[str, Any]:
    root = root.resolve()
    if not isinstance(project_id, str) or not project_id or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for char in project_id):
        raise ValueError("project_id must contain only letters, numbers, underscores or hyphens")
    project_dir = _safe_project_file(root, f"projects/{project_id}", "project directory")
    project = _read_json(project_dir / "project.json", "project contract")
    if project.get("project_id") != project_id:
        raise ValueError("project.json project_id does not match requested project")

    scene_ids = project.get("scene_ids", [])
    character_ids = project.get("character_ids", [])
    location_ids = project.get("location_ids", [])
    if not all(isinstance(items, list) for items in (scene_ids, character_ids, location_ids)):
        raise ValueError("project scene_ids, character_ids and location_ids must be arrays")

    scenes = []
    missing_scene_files = []
    seen_shots: set[str] = set()
    shot_count = 0
    referenced_characters: Counter[str] = Counter()
    referenced_locations: Counter[str] = Counter()
    explicit_blender_shots = []
    for scene_id in scene_ids:
        path = project_dir / "scenes" / f"{scene_id}.json"
        if not path.is_file():
            missing_scene_files.append(str(path.relative_to(root)))
            continue
        scene = _read_json(path, f"scene {scene_id}")
        if scene.get("scene_id") != scene_id or scene.get("project_id") != project_id:
            raise ValueError(f"Scene identity mismatch in {path}")
        scenes.append(scene)
        for character_id in scene.get("character_ids", []):
            referenced_characters[character_id] += 1
        location_id = scene.get("location_id")
        if location_id:
            referenced_locations[location_id] += 1
        for shot_id in scene.get("shot_ids", []):
            shot_path = project_dir / "shots" / f"{shot_id}.json"
            if not shot_path.is_file():
                continue
            shot = _read_json(shot_path, f"shot {shot_id}")
            if shot.get("shot_id") in seen_shots:
                raise ValueError(f"Duplicate shot ID: {shot_id}")
            if shot.get("project_id") != project_id or shot.get("scene_id") != scene_id:
                raise ValueError(f"Shot identity mismatch: {shot_id}")
            seen_shots.add(shot_id)
            shot_count += 1
            requirements = shot.get("production_requirements", {})
            if isinstance(requirements, dict) and (
                requirements.get("requires_3d") is True
                or requirements.get("requires_rigged_character_motion") is True
                or requirements.get("requires_physical_interaction") is True
                or requirements.get("requires_blender") is True
            ):
                explicit_blender_shots.append(shot_id)

    # Existing shot files may be listed by the project but not referenced by scene files.
    listed_shot_files = list((project_dir / "shots").glob("shot-*.json"))
    shot_file_count = len(listed_shot_files)
    unreferenced_shot_files = sorted(
        str(path.relative_to(root)) for path in listed_shot_files
        if _read_json(path, path.name).get("shot_id") not in seen_shots
    )

    character_records = []
    for character_id in character_ids:
        path = project_dir / "characters" / f"{character_id}.json"
        character_records.append({
            "character_id": character_id,
            "record_exists": path.is_file(),
            "glb_asset_id": f"character-{character_id}",
            "status": "pending_asset_creation",
            "usage_scene_count": referenced_characters.get(character_id, 0),
        })
    location_records = []
    for location_id in location_ids:
        path = project_dir / "locations" / f"{location_id}.json"
        location_records.append({
            "location_id": location_id,
            "record_exists": path.is_file(),
            "glb_asset_id": f"environment-{location_id}",
            "status": "pending_asset_creation",
            "usage_scene_count": referenced_locations.get(location_id, 0),
        })

    registry_path = project_dir / "assets" / "3d" / "asset_registry.json"
    registry = _read_json(registry_path, "3D asset registry") if registry_path.is_file() else {"assets": []}
    assets = registry.get("assets", [])
    if not isinstance(assets, list):
        raise ValueError("3D asset registry assets must be an array")
    validated_assets = []
    for asset in assets:
        if not isinstance(asset, dict):
            raise ValueError("3D asset registry contains a malformed record")
        uri = asset.get("uri", "")
        path = _safe_project_file(root, uri, "GLB asset URI") if isinstance(uri, str) and uri else root / "__missing__"
        valid, reason = _glb_check(path)
        validated_assets.append({
            "asset_id": asset.get("asset_id"),
            "uri": uri,
            "status": asset.get("status"),
            "valid": valid,
            "validation": reason,
        })

    executable = blender_executable or shutil.which("blender")
    blender_status = "not_found"
    blender_version = None
    if executable:
        try:
            probe = subprocess.run(
                [executable, "--version"], capture_output=True, text=True,
                timeout=10, check=False,
            )
            if probe.returncode == 0:
                blender_status = "available_on_audit_host"
                blender_version = (probe.stdout or probe.stderr).splitlines()[0][:200]
            else:
                blender_status = "probe_failed"
        except (OSError, subprocess.TimeoutExpired):
            blender_status = "probe_failed"

    valid_asset_count = sum(1 for item in validated_assets if item["valid"] and item["status"] in {"available", "approved"})
    missing_character_records = [item["character_id"] for item in character_records if not item["record_exists"]]
    missing_location_records = [item["location_id"] for item in location_records if not item["record_exists"]]
    blockers = []
    if missing_scene_files:
        blockers.append("missing_scene_records")
    if missing_character_records:
        blockers.append("missing_character_records")
    if missing_location_records:
        blockers.append("missing_location_records")
    if shot_file_count != shot_count or unreferenced_shot_files:
        blockers.append("shot_scene_index_mismatch")
    if not valid_asset_count:
        blockers.append("no_valid_approved_glb_assets")
    if explicit_blender_shots and blender_status != "available_on_audit_host":
        blockers.append("blender_executable_unavailable_on_audit_host")

    return {
        "schema_version": "1.0.0",
        "audit_type": "read_only_blender_project_readiness",
        "project_id": project_id,
        "project_title": project.get("title"),
        "source_root": str(project_dir.relative_to(root)),
        "counts": {
            "scenes_declared": len(scene_ids), "scenes_read": len(scenes),
            "shots_referenced_by_scenes": shot_count, "shot_files_present": shot_file_count,
            "characters_declared": len(character_ids), "locations_declared": len(location_ids),
            "registered_glb_assets": len(assets), "valid_approved_glb_assets": valid_asset_count,
            "explicit_blender_shots": len(explicit_blender_shots),
        },
        "blender_runtime": {
            "status": blender_status, "executable": executable,
            "version": blender_version,
            "host_scope": "the machine running this audit; not proof of availability on another production worker",
        },
        "asset_requirements": {
            "characters": character_records,
            "environments": location_records,
            "props": {
                "status": "manual_breakdown_required",
                "reason": "Existing storyboard records do not provide a validated reusable 3D prop inventory; do not infer GLB assets from prose alone.",
            },
        },
        "registered_assets": validated_assets,
        "explicit_blender_shot_ids": explicit_blender_shots,
        "missing_scene_files": missing_scene_files,
        "unreferenced_shot_files": unreferenced_shot_files,
        "blockers": blockers,
        "ready_for_blender_final_shots": not blockers,
        "render_started": False,
        "downloads_started": False,
        "ai_generation_started": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only Blender/GLB readiness audit.")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--blender-executable")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = audit_blender_readiness(args.root, args.project_id, args.blender_executable)
    encoded = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        destination = _safe_project_file(args.root.resolve(), str(args.output), "output path")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(encoded, encoding="utf-8")
    print(encoded, end="")


if __name__ == "__main__":
    main()
