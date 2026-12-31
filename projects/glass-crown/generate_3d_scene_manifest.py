"""Generate Glass Crown's project-local Blender/Three.js scene manifest.

Uses only the existing validated project, scene and shot records. It does not create
assets, download models, invoke Blender, render, or start AI generation.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def generate(root: Path, project_id: str = "glass-crown") -> dict:
    root = root.resolve()
    project_dir = (root / "projects" / project_id).resolve()
    if not project_dir.is_relative_to(root) or not project_dir.is_dir():
        raise ValueError("project directory is missing or outside repository root")
    project = json.loads((project_dir / "project.json").read_text(encoding="utf-8"))
    if project.get("project_id") != project_id:
        raise ValueError("project identity mismatch")
    scenes, shots = [], []
    seen = set()
    for scene_id in project.get("scene_ids", []):
        path = project_dir / "scenes" / f"{scene_id}.json"
        scene = json.loads(path.read_text(encoding="utf-8"))
        if scene.get("project_id") != project_id or scene.get("scene_id") != scene_id:
            raise ValueError(f"scene identity mismatch: {scene_id}")
        scenes.append({
            "scene_id": scene_id,
            "scene_number": scene.get("scene_number"),
            "slugline": scene.get("slugline"),
            "summary": scene.get("summary"),
            "character_ids": scene.get("character_ids", []),
            "location_id": scene.get("location_id"),
        })
        for shot_id in scene.get("shot_ids", []):
            if shot_id in seen:
                raise ValueError(f"duplicate shot reference: {shot_id}")
            seen.add(shot_id)
            shot_path = project_dir / "shots" / f"{shot_id}.json"
            shot = json.loads(shot_path.read_text(encoding="utf-8"))
            if shot.get("project_id") != project_id or shot.get("scene_id") != scene_id or shot.get("shot_id") != shot_id:
                raise ValueError(f"shot identity mismatch: {shot_id}")
            shots.append({
                **shot,
                "width": 1280,
                "height": 720,
                "fps": int(project.get("production", {}).get("frame_rate", 24)),
            })
    shot_files = list((project_dir / "shots").glob("shot-*.json"))
    if len(seen) != len(shot_files):
        raise ValueError(f"scene/shot index mismatch: {len(seen)} referenced vs {len(shot_files)} files")
    shots.sort(key=lambda item: (item.get("order", 0), item["shot_id"]))
    return {
        "schema_version": "1.0.0",
        "project_id": project_id,
        "title": project.get("title"),
        "scenes": scenes,
        "shots": shots,
        "assets": [],
        "asset_registry": f"projects/{project_id}/assets/3d/asset_registry.json",
        "engine_handoff": {
            "source_of_truth": "validated_project_scene_and_shot_records",
            "asset_status": "none_registered",
            "render_started": False,
            "generation_started": False,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--project-id", default="glass-crown")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    manifest = generate(args.root, args.project_id)
    output = args.output or Path("projects") / args.project_id / "assets" / "3d" / "scene_manifest.json"
    output = output if output.is_absolute() else args.root / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": "manifest_generated",
        "output": str(output),
        "scene_count": len(manifest["scenes"]),
        "shot_count": len(manifest["shots"]),
        "asset_count": len(manifest["assets"]),
        "render_started": False,
        "generation_started": False,
    }, indent=2))


if __name__ == "__main__":
    main()
