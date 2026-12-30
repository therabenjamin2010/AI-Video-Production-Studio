"""Prepare one human-reviewable ComfyUI video job per storyboard shot."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from generation.video_runner import build_video_requests
from production.generation_launcher import prepare_generation_job
from production.blender_preview_handoff import build_blender_preview_handoff


def _job_id(prefix: str, shot_id: str) -> str:
    value = re.sub(r"[^A-Za-z0-9_-]+", "-", f"{prefix}-{shot_id}").strip("-_")
    return value[:64].rstrip("-_")


def prepare_shot_video_jobs(root: str | Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Create video jobs from storyboard shots and transferred keyframe references; never execute."""
    project = Path(root).resolve()
    if not isinstance(payload, dict):
        raise ValueError("request must be an object")
    shots_path = project / "storyboard/shots.json"
    map_path = project / "build/shot_reference_map.json"
    if not shots_path.is_file():
        raise FileNotFoundError("storyboard/shots.json not found; run the storyboard workflow first")
    if not map_path.is_file():
        raise FileNotFoundError("shot reference map not found; transfer verified shot images first")
    import json
    shots_doc = json.loads(shots_path.read_text(encoding="utf-8"))
    map_doc = json.loads(map_path.read_text(encoding="utf-8"))
    reference_map = map_doc.get("reference_map", map_doc) if isinstance(map_doc, dict) else {}
    if not isinstance(reference_map, dict) or not reference_map:
        raise ValueError("shot reference map contains no transferred reference images")
    prefix = str(payload.get("job_prefix", "video")).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,24}", prefix):
        raise ValueError("job_prefix must use 1-25 letters, numbers, underscores or hyphens")
    requests = build_video_requests(
        shots_doc,
        width=int(payload.get("width", 832)),
        height=int(payload.get("height", 480)),
        fps=int(payload.get("fps", 24)),
        reference_map=reference_map,
        shot_reference_map=reference_map,
    )
    if not requests:
        raise ValueError("storyboard contains no shots to prepare")
    missing_references = [item.shot_id for item in requests if not item.reference_image_filename]
    if missing_references:
        raise ValueError("video jobs require a transferred keyframe for every shot; missing: " +
                         ", ".join(missing_references[:20]))
    model_path = str(payload.get("model_path", "")).strip()
    workflow_template_path = str(payload.get("workflow_template_path", "")).strip()
    if not workflow_template_path:
        raise ValueError("workflow_template_path is required")
    template_rel = Path(workflow_template_path)
    if template_rel.is_absolute() or ".." in template_rel.parts:
        raise ValueError("workflow template path must remain inside the project")
    template_file = project / template_rel
    if not template_file.is_file():
        raise FileNotFoundError("video workflow template does not exist inside the project")
    import json
    template = json.loads(template_file.read_text(encoding="utf-8"))
    bindings = template.get("bindings", {}) if isinstance(template, dict) else {}
    if not isinstance(bindings, dict) or "reference_image_filename" not in bindings:
        raise ValueError("video workflow template must bind reference_image_filename to a ComfyUI image-loader input")
    preview_opt_in = payload.get("use_blender_previews_as_reference", False)
    if not isinstance(preview_opt_in, bool):
        raise ValueError("use_blender_previews_as_reference must be a boolean")
    preview_handoff = {"status": "not_requested", "preview_count": 0,
                       "compatible_reference_count": 0,
                       "message": "No Blender preview handoff was requested."}
    previews_by_shot = {}
    if preview_opt_in:
        preview_handoff = build_blender_preview_handoff(
            project, payload.get("blender_preview_manifest_path"), shots_doc, template
        )
        previews_by_shot = preview_handoff.pop("by_shot", {})
    server = str(payload.get("server", "http://127.0.0.1:8188"))
    prepared = []
    for request in requests:
        metadata = {
            "reference_image_filename": request.reference_image_filename,
            "reference_asset_ids": list(request.reference_asset_ids),
            "selected_reference_asset_id": request.reference_image_asset_id,
            "duration_seconds": request.duration_seconds,
            "camera": {},
            "reference_map_path": "build/shot_reference_map.json",
            "blender_preview_handoff": previews_by_shot.get(request.shot_id, {
                "status": "not_requested", "previews": [],
                "generation_input": "existing_reference_image",
            }),
        }
        result = prepare_generation_job(project, {
            "engine": "video", "job_id": _job_id(prefix, request.shot_id),
            "model_path": model_path, "workflow_template_path": workflow_template_path,
            "server": server, "prompt": request.prompt,
            "negative_prompt": request.negative_prompt,
            "width": request.width, "height": request.height, "fps": request.fps,
            "duration_seconds": request.duration_seconds, "seed": request.seed,
            "project_id": request.project_id, "scene_id": request.scene_id,
            "shot_id": request.shot_id, "shot_metadata": metadata,
        })
        prepared.append({
            "job_id": result["job"]["job_id"], "shot_id": request.shot_id,
            "reference_image_filename": request.reference_image_filename,
            "status": result["job"]["status"],
        })
    return {
        "status": "prepared_for_review",
        "prepared_count": len(prepared),
        "jobs": prepared,
        "generation_started": False,
        "blender_preview_handoff": preview_handoff,
        "message": f"Prepared {len(prepared)} video job(s). All await individual approval; no video generation has started.",
    }
