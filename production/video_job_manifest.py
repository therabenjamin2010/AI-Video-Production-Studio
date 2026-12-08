"""Export completed, locally verified video jobs as a standard video manifest."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def export_video_job_manifest(root: str | Path, output_path: str = "build/video_manifest.json",
                              project_id: str | None = None) -> dict[str, Any]:
    project = Path(root).resolve()
    target = Path(output_path)
    if target.is_absolute() or not target.parts or ".." in target.parts:
        raise ValueError("output_path must be a safe project-relative path")
    folder = project / "build/generation-jobs"
    records = []
    if folder.is_dir():
        for path in folder.glob("*.json"):
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(item, dict) or item.get("engine") != "video":
                continue
            if project_id and item.get("project_id") != project_id:
                continue
            records.append(item)
    project_ids = {str(item.get("project_id")) for item in records if item.get("project_id")}
    if project_id is None and len(project_ids) > 1:
        raise ValueError("multiple projects have video jobs; provide project_id to export one project at a time")
    if project_id is None and project_ids:
        project_id = next(iter(project_ids))
    latest: dict[str, dict[str, Any]] = {}
    for item in sorted(records, key=lambda x: str(x.get("updated_at", ""))):
        shot_id = str(item.get("shot_id") or item.get("job_id") or "")
        if shot_id:
            latest[shot_id] = item
    requests, results = [], []
    for item in latest.values():
        request_data = item.get("request") or {}
        requests.append({
            "job_id": item.get("job_id"), "project_id": item.get("project_id"),
            "scene_id": item.get("scene_id"), "shot_id": item.get("shot_id"),
            "prompt": item.get("prompt", ""),
            "negative_prompt": request_data.get("negative_prompt", ""),
            "width": request_data.get("width"), "height": request_data.get("height"),
            "fps": request_data.get("fps"), "duration_seconds": request_data.get("duration_seconds"),
            "seed": request_data.get("seed"),
            "reference_image_filename": item.get("shot_metadata", {}).get("reference_image_filename"),
        })
        result = item.get("result") or {}
        status = item.get("status", "unknown")
        local_path = result.get("local_output")
        verified = False
        if status == "succeeded" and isinstance(local_path, str):
            candidate = Path(local_path)
            if not candidate.is_absolute() and ".." not in candidate.parts:
                candidate = project / candidate
            try:
                verified = candidate.resolve().is_relative_to(project) and candidate.is_file()
            except (OSError, ValueError):
                verified = False
        if status == "succeeded" and not verified:
            status = "failed"
        results.append({
            "job_id": item.get("job_id"),
            "status": "succeeded" if status == "succeeded" else status,
            "output_uri": str(Path(local_path).resolve()) if verified else None,
            "message": "Local video output file exists; run FFprobe QC before assembly." if verified
                       else item.get("error") or item.get("progress", {}).get("message", ""),
        })
    document = {
        "schema_version": "1.0.0", "manifest_type": "shot_video_generation",
        "project_id": project_id or (requests[0].get("project_id") if requests else None),
        "backend": "comfyui-approved-jobs", "execution_mode": "approved_jobs",
        "request_count": len(requests), "result_count": len(results),
        "succeeded_count": sum(1 for x in results if x.get("status") == "succeeded"),
        "failed_count": sum(1 for x in results if x.get("status") == "failed"),
        "requests": requests, "results": results,
        "notes": ["Only completed jobs with a verified local output file are marked succeeded.",
                  "Run generation.video_asset_bridge and quality.video_qc before film assembly.",
                  "A job status alone is not treated as proof of a video file."],
    }
    destination = project / target
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    return {"manifest": document, "output_path": str(target)}
