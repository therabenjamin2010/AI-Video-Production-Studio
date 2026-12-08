"""Prepare one human-reviewable ComfyUI image job per approved shot prompt."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from production.generation_launcher import prepare_generation_job


def _safe_job_id(prefix: str, shot_id: str) -> str:
    base = re.sub(r"[^A-Za-z0-9_-]+", "-", f"{prefix}-{shot_id}").strip("-_")
    if not base or not base[0].isalnum():
        base = "shot-" + base
    return base[:64].rstrip("-_")


def _load_reference_map(project: Path) -> dict[str, str]:
    path = project / "build/character_reference_map.json"
    if not path.is_file():
        return {}
    document = json.loads(path.read_text(encoding="utf-8"))
    mapping = document.get("reference_map", document) if isinstance(document, dict) else {}
    return mapping if isinstance(mapping, dict) else {}


def prepare_shot_manifest_jobs(root: str | Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Create awaiting-approval jobs from build/shot_prompt_manifest.json; never executes them."""
    project = Path(root).resolve()
    if not isinstance(payload, dict):
        raise ValueError("request must be an object")
    manifest_path = project / "build/shot_prompt_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Shot prompt manifest not found. Run the production workflow first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    shots = manifest.get("shots") if isinstance(manifest, dict) else None
    if not isinstance(shots, list) or not shots:
        raise ValueError("shot prompt manifest must contain at least one shot")
    if manifest.get("generation_started") is not False:
        raise ValueError("manifest must be an unexecuted prompt export")
    dimensions = manifest.get("image_dimensions") or {}
    width, height = int(dimensions.get("width", 1024)), int(dimensions.get("height", 576))
    prefix = str(payload.get("job_prefix", "shot")).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,24}", prefix):
        raise ValueError("job_prefix must use 1-25 letters, numbers, underscores or hyphens")
    model_path = str(payload.get("model_path", "")).strip()
    server = str(payload.get("server", "http://127.0.0.1:8188"))
    project_id = str(manifest.get("project_id") or "studio-project")
    reference_map = _load_reference_map(project)
    prepared = []
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError("each manifest shot must be an object")
        shot_id = str(shot.get("shot_id", "")).strip()
        prompt = str(shot.get("prompt", "")).strip()
        if not shot_id or not prompt:
            raise ValueError("every manifest shot needs a shot_id and prompt")
        job_id = _safe_job_id(prefix, shot_id)
        camera = shot.get("camera") or {}
        continuity = shot.get("continuity") or {}
        reference_filename = None
        for character_id in continuity.get("character_ids", []):
            if character_id in reference_map:
                reference_filename = reference_map[character_id]
                break
        if not reference_filename and continuity.get("location_id") in reference_map:
            reference_filename = reference_map[continuity["location_id"]]
        if reference_filename and ("/" in str(reference_filename) or chr(92) in str(reference_filename)):
            reference_filename = None
        camera_description = ", ".join(str(camera.get(key, "")) for key in ("shot_size", "angle", "movement") if camera.get(key))
        final_prompt = prompt + (f" Camera composition: {camera_description}." if camera_description else "")
        metadata = {
            "aspect_ratio": shot.get("aspect_ratio") or manifest.get("aspect_ratio"),
            "order": shot.get("order"),
            "duration_seconds": shot.get("duration_seconds"),
            "camera": camera,
            "continuity": continuity,
            "reference_image_filename": reference_filename,
            "reference_asset_ids": shot.get("reference_asset_ids") or [],
            "manifest_path": "build/shot_prompt_manifest.json",
            "reference_image_filename": reference_filename,
        }
        result = prepare_generation_job(project, {
            "engine": "image", "job_id": job_id, "model_path": model_path,
            "server": server, "prompt": final_prompt,
            "negative_prompt": str(shot.get("negative_prompt") or ""),
            "width": width, "height": height, "seed": shot.get("seed"),
            "project_id": project_id, "scene_id": str(shot.get("scene_id") or "scene-1"),
            "shot_id": shot_id, "shot_metadata": metadata,
        })
        prepared.append({"job_id": job_id, "shot_id": shot_id, "status": result["job"]["status"]})
    return {
        "status": "prepared_for_review",
        "manifest_path": "build/shot_prompt_manifest.json",
        "project_id": project_id,
        "prepared_count": len(prepared),
        "jobs": prepared,
        "generation_started": False,
        "message": f"Prepared {len(prepared)} image job(s). All await individual human approval; no generation has started.",
    }
