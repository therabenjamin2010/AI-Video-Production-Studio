"""Bridge reviewed scene-to-shot packages into individually reviewable generation jobs."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _safe_relative(root: Path, value: str, label: str) -> Path:
    if not isinstance(value, str) or not value.strip() or Path(value).is_absolute():
        raise ValueError(f"{label} must be a non-empty project-relative path")
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"{label} escapes the project root")
    return path


def _load_approved_blender_references(project: Path, project_id: str,
                                         payload: dict[str, Any]) -> dict[str, str]:
    if not payload.get("use_blender_reference_frames"):
        return {}
    if payload.get("blender_reference_frames_approved") is not True:
        raise ValueError("Blender reference stills must be explicitly reviewed and approved before generation handoff")
    manifest_rel = payload.get(
        "blender_reference_manifest_file",
        f"build/three-d/{project_id}/renders/render_manifest.json",
    )
    manifest_path = _safe_relative(project, manifest_rel, "Blender reference manifest")
    if not manifest_path.is_file():
        raise FileNotFoundError("Blender reference render manifest does not exist")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (not isinstance(manifest, dict) or manifest.get("project_id") != project_id
            or manifest.get("render_type") != "3d_reference_stills"
            or manifest.get("final_video_created") is not False
            or manifest.get("human_review_required") is not True):
        raise ValueError("Blender reference manifest is malformed or not a review-gated reference render")
    results = manifest.get("results")
    if not isinstance(results, list) or not results:
        raise ValueError("Blender reference manifest contains no rendered frames")
    reference_map: dict[str, str] = {}
    for item in results:
        if not isinstance(item, dict) or not isinstance(item.get("shot_id"), str):
            raise ValueError("Blender reference manifest contains an invalid shot record")
        shot_id = item["shot_id"]
        if shot_id in reference_map:
            raise ValueError(f"duplicate Blender reference frame for shot {shot_id}")
        frame_path = _safe_relative(project, item.get("output"), "Blender reference frame")
        if frame_path.suffix.lower() != ".png" or not frame_path.is_file() or frame_path.stat().st_size > 25 * 1024 * 1024:
            raise ValueError(f"Blender reference frame for {shot_id} must be an existing PNG no larger than 25 MiB")
        with frame_path.open("rb") as stream:
            if stream.read(8) != b"\x89PNG\r\n\x1a\n":
                raise ValueError(f"Blender reference frame for {shot_id} is not a valid PNG")
        reference_map[shot_id] = str(frame_path.relative_to(project))
    return reference_map


def prepare_scene_generation_jobs(root: str | Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Prepare selected planned shot jobs through the existing validation launcher.

    Each prepared job remains awaiting human approval. Partial success is reported
    per shot; no job is approved or executed by this bridge.
    """
    from production.generation_launcher import prepare_generation_job

    project = Path(root).resolve()
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")
    project_id = str(payload.get("project_id", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
        raise ValueError("project_id must use 1-64 safe letters, numbers, underscores or hyphens")
    package_rel = f"build/scene-to-shot/{project_id}/production_package.json"
    package_path = _safe_relative(project, package_rel, "production package")
    if not package_path.is_file() or package_path.stat().st_size > 25 * 1024 * 1024:
        raise ValueError("production package is missing or exceeds the 25 MB limit")
    package = json.loads(package_path.read_text(encoding="utf-8"))
    if not isinstance(package, dict) or package.get("project", {}).get("project_id") != project_id:
        raise ValueError("production package is malformed or project ID does not match")
    if package.get("automatic_generation_performed") is not False:
        raise ValueError("package failed the no-automatic-generation safety check")
    shots = package.get("shots")
    if not isinstance(shots, list) or not shots:
        raise ValueError("production package contains no shots")
    engines = payload.get("engines", ["image", "video"])
    if not isinstance(engines, list) or not engines or any(x not in {"image", "video"} for x in engines) or len(set(engines)) != len(engines):
        raise ValueError("engines must be a unique non-empty list containing image and/or video")
    prefix = str(payload.get("job_id_prefix", project_id)).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,35}", prefix):
        raise ValueError("job_id_prefix must use 1-36 safe letters, numbers, underscores or hyphens")
    server = str(payload.get("server", "http://127.0.0.1:8188"))
    image_model = str(payload.get("image_model_path", "")).strip()
    video_model = str(payload.get("video_model_path", "")).strip()
    workflow = str(payload.get("workflow_template_path", "")).strip()
    if "image" in engines and not image_model:
        raise ValueError("image_model_path is required when preparing image jobs")
    if "video" in engines and (not video_model or not workflow):
        raise ValueError("video_model_path and workflow_template_path are required for video jobs")
    negative = str(payload.get("negative_prompt", ""))
    if len(negative) > 5000:
        raise ValueError("negative_prompt cannot exceed 5,000 characters")
    blender_references = _load_approved_blender_references(project, project_id, payload)
    selected_shot_ids = payload.get("shot_ids")
    if selected_shot_ids is not None:
        if not isinstance(selected_shot_ids, list) or not selected_shot_ids or any(not isinstance(x, str) for x in selected_shot_ids):
            raise ValueError("shot_ids must be a non-empty list of shot IDs")
        if len(set(selected_shot_ids)) != len(selected_shot_ids):
            raise ValueError("shot_ids cannot contain duplicates")
    selected = [shot for shot in shots if selected_shot_ids is None or shot.get("shot_id") in selected_shot_ids]
    if not selected:
        raise ValueError("none of the selected shot IDs exist in this package")
    if selected_shot_ids is not None and {s.get("shot_id") for s in selected} != set(selected_shot_ids):
        raise ValueError("one or more selected shot IDs do not exist in this package")
    report_path = _safe_relative(project,
        f"build/scene-to-shot/{project_id}/generation-queue.json", "generation queue report")
    report = {
        "schema_version": "1.0.0", "project_id": project_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "preparation_in_progress", "automatic_approval_performed": False,
        "automatic_execution_performed": False, "items": [],
    }
    planned_by_key = {(item.get("shot_id"), item.get("engine")): item
                      for item in package.get("generation_jobs", [])}
    for index, shot in enumerate(selected, 1):
        shot_id = shot.get("shot_id")
        scene_id = shot.get("scene_id")
        generation = shot.get("generation", {})
        for engine in engines:
            planned = planned_by_key.get((shot_id, engine))
            if not planned:
                report["items"].append({"shot_id": shot_id, "engine": engine,
                    "status": "failed", "error": "matching planned job specification is missing"})
                continue
            suffix = "img" if engine == "image" else "vid"
            job_id = f"{prefix}-s{index:03d}-{suffix}"
            job_payload = {
                "engine": engine, "job_id": job_id, "server": server,
                "model_path": image_model if engine == "image" else video_model,
                "workflow_template_path": workflow if engine == "video" else "",
                "prompt": planned.get("prompt", ""),
                "negative_prompt": negative or planned.get("negative_prompt", ""),
                "width": planned.get("width"), "height": planned.get("height"),
                "fps": planned.get("fps"), "duration_seconds": planned.get("duration_seconds"),
                "project_id": project_id, "scene_id": scene_id, "shot_id": shot_id,
                "seed": payload.get("seed"),
                **({"reference_image_path": blender_references[shot_id]}
                    if engine == "video" and shot_id in blender_references else {}),
                "shot_metadata": {
                    "aspect_ratio": planned.get("aspect_ratio") or package.get("project", {}).get("aspect_ratio"),
                    "duration_seconds": planned.get("duration_seconds"),
                    "fps": planned.get("fps"),
                    "reference_asset_ids": list(generation.get("reference_asset_ids", [])),
                    "continuity_lock_applied": bool(generation.get("continuity_lock_applied", False)),
                    "continuity": shot.get("continuity", {}),
                    "visual_style": package.get("project", {}).get("visual_style", ""),
                    "camera": shot.get("camera", {}),
                    "reference_source": "blender_rendered_still" if engine == "video" and shot_id in blender_references else None,
                    "reference_image_path": blender_references.get(shot_id) if engine == "video" else None,
                },
            }
            try:
                prepared = prepare_generation_job(project, job_payload)
                report["items"].append({"shot_id": shot_id, "scene_id": scene_id,
                    "engine": engine, "job_id": job_id, "status": "awaiting_approval",
                    "message": prepared.get("message")})
            except Exception as exc:
                report["items"].append({"shot_id": shot_id, "scene_id": scene_id,
                    "engine": engine, "job_id": job_id, "status": "failed",
                    "error": str(exc)[:2000]})
    counts = {status: sum(1 for item in report["items"] if item["status"] == status)
              for status in ("awaiting_approval", "failed")}
    report["summary"] = {"prepared": counts["awaiting_approval"], "failed": counts["failed"],
    report["summary"] = {"prepared": counts["awaiting_approval"], "failed": counts["failed"],
                         "selected_shots": len(selected), "engines": engines,
                         "blender_reference_frames_used": len(blender_references)}
    report["status"] = "prepared_review_required" if counts["awaiting_approval"] and not counts["failed"] else (
        "partially_prepared_review_required" if counts["awaiting_approval"] else "preparation_failed")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # Reflect queue outcomes in the saved production package for later review.
    for planned in package.get("generation_jobs", []):
        item = next((x for x in report["items"]
                     if x.get("shot_id") == planned.get("shot_id") and x.get("engine") == planned.get("engine")), None)
        if item:
            planned["queue_status"] = item["status"]
            planned["prepared_job_id"] = item.get("job_id")
            if item.get("error"):
                planned["queue_error"] = item["error"]
    package["generation_queue"] = report
    package["production_status"] = report["status"]
    package["automatic_approval_performed"] = False
    package["automatic_execution_performed"] = False
    package_path.write_text(json.dumps(package, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"status": report["status"], "report": report,
            "blender_reference_frames_used": len(blender_references),
            "report_path": str(report_path.relative_to(project)),
            "message": f"Prepared {counts['awaiting_approval']} generation jobs; {counts['failed']} failed validation. Every prepared job still awaits individual human approval."}
