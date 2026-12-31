"""Guarded launcher for Blender headless 3D reference-frame rendering."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _inside(root: Path, value: str, field: str) -> Path:
    if not isinstance(value, str) or not value.strip() or Path(value).is_absolute():
        raise ValueError(f"{field} must be a non-empty project-relative path")
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"{field} escapes the project root")
    return path


def prepare_blender_render(root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate a render request and return a safe command without executing it."""
    root = root.resolve()
    project_id = payload.get("project_id")
    if not isinstance(project_id, str) or not project_id or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in project_id):
        raise ValueError("project_id must contain only letters, numbers, underscores or hyphens")
    manifest_file = payload.get("manifest_file", f"build/three-d/{project_id}/scene_manifest.json")
    manifest_path = _inside(root, manifest_file, "manifest_file")
    if not manifest_path.is_file():
        raise FileNotFoundError(f"3D scene manifest not found: {manifest_file}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("project_id") != project_id:
        raise ValueError("3D scene manifest project_id does not match")
    scene_id = payload.get("scene_id")
    scenes = manifest.get("scenes", [])
    if scene_id is not None and scene_id not in {item.get("scene_id") for item in scenes}:
        raise ValueError("scene_id is not present in the 3D scene manifest")
    selected_scenes = [item for item in scenes if scene_id is None or item.get("scene_id") == scene_id]
    selected_ids = {item.get("scene_id") for item in selected_scenes}
    requested_shots = payload.get("shot_ids")
    if requested_shots is not None and (not isinstance(requested_shots, list) or not requested_shots or any(not isinstance(value, str) or not value.strip() for value in requested_shots) or len(requested_shots) != len(set(requested_shots))):
        raise ValueError("shot_ids must be a non-empty array of unique shot IDs")
    shots = [item for item in manifest.get("shots", []) if item.get("scene_id") in selected_ids and (requested_shots is None or item.get("shot_id") in requested_shots)]
    if requested_shots is not None and {item.get("shot_id") for item in shots} != set(requested_shots):
        raise ValueError("one or more requested shot IDs are missing from the selected 3D manifest")
    if not shots:
        raise ValueError("selected scene has no shots to render")
    assets = manifest.get("assets", [])
    for asset in assets:
        if not isinstance(asset, dict) or not asset.get("uri"):
            raise ValueError("3D manifest contains an invalid asset record")
        asset_path = _inside(root, asset["uri"], "GLB asset uri")
        if (asset_path.suffix.lower() != ".glb" or not asset_path.is_file()
                or asset_path.stat().st_size > 512 * 1024 * 1024):
            raise ValueError(f"GLB asset is missing, oversized or has an invalid extension: {asset['uri']}")
        with asset_path.open("rb") as stream:
            header = stream.read(12)
        if len(header) < 12 or header[:4] != b"glTF" or int.from_bytes(header[4:8], "little") != 2:
            raise ValueError(f"GLB asset is not a valid GLB 2.0 container: {asset['uri']}")
        if asset.get("status") not in {"available", "approved"}:
            raise ValueError(f"GLB asset is not available or approved: {asset.get('asset_id')}")
    if not assets:
        raise ValueError("No approved GLB assets are registered; Blender rendering is not ready")
    executable = payload.get("blender_executable") or shutil.which("blender")
    if not isinstance(executable, str) or not executable.strip():
        return {
            "status": "blocked_blender_not_installed",
            "project_id": project_id,
            "scene_count": len(selected_scenes),
            "shot_count": len(shots),
            "render_started": False,
            "message": "Blender was not found. Install it on the rendering worker; this tool will not download or install it.",
        }
    output_dir_value = payload.get("output_dir", f"build/three-d/{project_id}/renders")
    output_dir = _inside(root, output_dir_value, "output_dir")
    final_video = payload.get("render_final_video", False)
    if not isinstance(final_video, bool):
        raise ValueError("render_final_video must be a boolean")
    if final_video and not requested_shots:
        raise ValueError("final-shot rendering requires explicit shot_ids; whole-project final renders are blocked")
    motion_previews = payload.get("render_camera_motion_previews", False)
    if not isinstance(motion_previews, bool):
        raise ValueError("render_camera_motion_previews must be a boolean")
    camera_animation = payload.get("render_camera_animation_preview", False)
    if not isinstance(camera_animation, bool):
        raise ValueError("render_camera_animation_preview must be a boolean")
    character_animation = payload.get("render_character_animation_preview", False)
    if not isinstance(character_animation, bool):
        raise ValueError("render_character_animation_preview must be a boolean")
    script_path = root / "engines" / "blender_render_references.py"
    if not script_path.is_file():
        raise FileNotFoundError("Blender reference renderer script is missing")
    command = [
        executable, "--background", "--python", str(script_path), "--",
        "--root", str(root), "--manifest", str(manifest_path),
        "--output-dir", str(output_dir),
    ]
    if scene_id:
        command.extend(["--scene-id", scene_id])
    if motion_previews:
        command.append("--motion-previews")
    if camera_animation:
        command.append("--camera-animation")
    if character_animation:
        command.append("--character-animation")
    if final_video:
        command.append("--final-video")
    if requested_shots:
        command.extend(["--shot-ids", ",".join(requested_shots)])
    return {
        "status": "ready_for_approval",
        "project_id": project_id,
        "scene_count": len(selected_scenes),
        "shot_count": len(shots),
        "asset_count": len(assets),
        "output_dir": str(output_dir.relative_to(root)),
        "command": command,
        "render_started": False,
        "render_type": "final_shot_videos" if final_video else "3d_reference_stills_with_optional_camera_animation" if camera_animation else "3d_reference_stills",
        "final_video_enabled": final_video,
        "selected_shot_ids": requested_shots,
        "camera_motion_previews_enabled": motion_previews,
        "camera_animation_preview_enabled": camera_animation,
        "character_animation_preview_enabled": character_animation,
        "message": "Validated. No rendering starts until explicitly approved and executed.",
    }


def run_approved_blender_render(root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Execute only after the caller explicitly supplies approved=true and execute=true."""
    if payload.get("approved") is not True or payload.get("execute") is not True:
        raise ValueError("Blender rendering requires explicit approved=true and execute=true")
    plan = prepare_blender_render(root, payload)
    if plan["status"] != "ready_for_approval":
        return plan
    timeout = payload.get("timeout_seconds", 1800)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= 7200:
        raise ValueError("timeout_seconds must be an integer from 1 to 7200")
    result = subprocess.run(plan["command"], cwd=Path(root).resolve(),
                            capture_output=True, text=True, timeout=timeout, check=False)
    return {
        **{key: value for key, value in plan.items() if key != "command"},
        "status": "completed" if result.returncode == 0 else "failed",
        "render_started": True,
        "return_code": result.returncode,
        "stdout": result.stdout[-12000:],
        "stderr": result.stderr[-12000:],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare or execute approved Blender 3D reference renders.")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--manifest-file")
    parser.add_argument("--scene-id")
    parser.add_argument("--shot-ids", help="Comma-separated shot IDs; required for final-video rendering")
    parser.add_argument("--final-video", action="store_true", help="Render selected shots as final MP4 clips")
    parser.add_argument("--output-dir")
    parser.add_argument("--motion-previews", action="store_true")
    parser.add_argument("--camera-animation", action="store_true")
    parser.add_argument("--character-animation", action="store_true")
    parser.add_argument("--blender-executable")
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    payload = {
        "project_id": args.project_id,
        "manifest_file": args.manifest_file,
        "scene_id": args.scene_id,
        "shot_ids": args.shot_ids.split(",") if args.shot_ids else None,
        "render_final_video": args.final_video,
        "output_dir": args.output_dir,
        "render_camera_motion_previews": args.motion_previews,
        "render_camera_animation_preview": args.camera_animation,
        "render_character_animation_preview": args.character_animation,
        "blender_executable": args.blender_executable,
        "approved": args.approve,
        "execute": args.execute,
    }
    payload = {key: value for key, value in payload.items() if value is not None}
    result = run_approved_blender_render(args.root, payload) if args.approve or args.execute else prepare_blender_render(args.root, payload)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
