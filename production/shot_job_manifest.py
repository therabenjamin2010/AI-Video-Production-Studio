"""Export completed, locally verified shot-generation jobs as a standard image manifest."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def export_shot_job_manifest(root: str | Path, output_path: str = "build/shot_keyframe_manifest.json",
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
            if not isinstance(item, dict) or item.get("engine") != "image":
                continue
            if project_id and item.get("project_id") != project_id:
                continue
            records.append(item)
    project_ids = {str(item.get("project_id")) for item in records if item.get("project_id")}
    if project_id is None and len(project_ids) > 1:
        raise ValueError("multiple projects have image jobs; provide project_id to export one project at a time")
    if project_id is None and project_ids:
        project_id = next(iter(project_ids))
    # Keep the latest attempt for each shot so a stale success cannot mask a newer failure.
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
            "asset_id": item.get("job_id"), "subject_type": "shot",
            "subject_id": item.get("shot_id"), "prompt": item.get("prompt", ""),
            "negative_prompt": request_data.get("negative_prompt", ""),
            "width": request_data.get("width"), "height": request_data.get("height"),
            "seed": request_data.get("seed"),
            "reference_asset_ids": item.get("shot_metadata", {}).get("reference_asset_ids", []),
        })
        result = item.get("result") or {}
        status = item.get("status", "unknown")
        local = result.get("local_output") or {}
        local_path = local.get("path") if isinstance(local, dict) else local
        verified_local = False
        if status == "succeeded" and isinstance(local_path, str):
            candidate = Path(local_path)
            if not candidate.is_absolute() and ".." not in candidate.parts:
                verified_local = (project / candidate).is_file()
        if status == "succeeded" and not verified_local:
            status = "failed"
        results.append({
            "job_id": item.get("job_id"), "status": "succeeded" if status == "succeeded" else status,
            "output_uri": result.get("output_uri") if status == "succeeded" and verified_local else None,
            "local_output": local_path if verified_local else None,
            "message": "Output file exists and was localized by the generation launcher."
                       if verified_local else item.get("error") or item.get("progress", {}).get("message", ""),
        })
    document = {
        "schema_version": "1.0.0",
        "project_id": project_id or (requests[0].get("project_id") if requests else None),
        "backend": "comfyui-approved-jobs",
        "execution_mode": "approved_jobs",
        "request_count": len(requests), "result_count": len(results),
        "requests": requests, "results": results,
        "verified_image_count": sum(1 for x in results if x.get("status") == "succeeded" and x.get("local_output")),
        "generation_started": any(x.get("status") == "succeeded" for x in results),
        "notes": ["Only completed jobs with a verified local image file are marked succeeded.",
                  "Use generation.asset_bridge to upload verified images as ComfyUI input references.",
                  "A job status alone is not treated as proof of an image file."],
    }
    destination = project / target
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"manifest": document, "output_path": str(target)}
