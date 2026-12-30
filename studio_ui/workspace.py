"""Read-only asset and review aggregation for the browser workspace."""
from __future__ import annotations
import json
import mimetypes
from pathlib import Path
from typing import Any

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv"}
AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".flac", ".m4a"}
MODEL_EXTS = {".glb"}
MEDIA_EXTS = IMAGE_EXTS | VIDEO_EXTS | AUDIO_EXTS

def _read(root: Path, relative: str) -> dict[str, Any]:
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}

def _local_media(root: Path, value: Any) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    candidate = Path(value)
    if candidate.is_absolute():
        try:
            relative = candidate.resolve().relative_to(root.resolve())
        except ValueError:
            return None
    else:
        relative = candidate
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file() or path.suffix.lower() not in MEDIA_EXTS:
        return None
    return relative.as_posix()

def build_workspace(root: Path) -> dict[str, Any]:
    assets: list[dict[str, Any]] = []
    def collect(manifest_path: str, kind: str, category: str):
        manifest = _read(root, manifest_path)
        requests = {x.get("job_id"): x for x in manifest.get("requests", [])
                    if isinstance(x, dict) and x.get("job_id")}
        for result in manifest.get("results", []):
            if not isinstance(result, dict):
                continue
            request = requests.get(result.get("job_id"), {})
            raw = result.get("output_path") or result.get("local_path") or result.get("path") or result.get("audio_file") or result.get("output_uri")
            local = _local_media(root, raw)
            if not local:
                continue
            subject = request.get("subject_id") or request.get("character_id") or request.get("location_id") or request.get("shot_id")
            assets.append({
                "asset_id": str(result.get("asset_id") or result.get("job_id") or local),
                "job_id": result.get("job_id"), "kind": kind, "category": request.get("subject_type") or category,
                "subject_id": subject, "label": request.get("subject_name") or request.get("shot_id") or request.get("character_id") or subject or Path(local).name,
                "status": result.get("status", "unknown"), "path": local,
                "media_type": mimetypes.guess_type(local)[0] or "application/octet-stream"
            })
    collect("build/generation_manifest.json", "keyframe", "shot")
    collect("reference_image_manifest.json", "reference", "reference")
    collect("keyframe_manifest.json", "keyframe", "shot")
    collect("video_manifest_local.json", "video", "shot")
    collect("dialogue_audio_manifest.json", "audio", "dialogue")
    # Image/video jobs created through the browser UI persist their localized
    # output inside individual job records rather than a generation manifest.
    jobs_dir = root / "build" / "generation-jobs"
    if jobs_dir.is_dir():
        for job_file in sorted(jobs_dir.glob("*.json")):
            job = _read(root, job_file.relative_to(root).as_posix())
            result = job.get("result") or {}
            local_output = result.get("local_output")
            raw = local_output.get("path") if isinstance(local_output, dict) else local_output
            local = _local_media(root, raw)
            if not local or any(asset["path"] == local for asset in assets):
                continue
            engine = job.get("engine")
            kind = "video" if engine == "video" else "keyframe"
            assets.append({
                "asset_id": str(job.get("job_id") or local),
                "job_id": job.get("job_id"), "kind": kind,
                "category": "shot", "subject_id": job.get("shot_id"),
                "label": str(job.get("shot_id") or job.get("job_id") or Path(local).name),
                "status": job.get("status", "unknown"), "path": local,
                "media_type": mimetypes.guess_type(local)[0] or "application/octet-stream"
            })
    # Bridge manifests carry subject IDs and local file paths for generated references.
    for manifest_path, kind in [("character_reference_map.json", "reference"), ("shot_reference_map.json", "keyframe")]:
        data = _read(root, manifest_path)
        for item in data.get("assets", []):
            if not isinstance(item, dict):
                continue
            local = _local_media(root, item.get("local_path") or item.get("path"))
            if not local:
                continue
            if any(a["path"] == local for a in assets):
                continue
            assets.append({"asset_id": str(item.get("asset_id") or item.get("subject_id") or item.get("job_id") or local),
                "job_id": item.get("job_id"), "kind": kind,
                "category": item.get("subject_type", "reference"),
                "subject_id": item.get("subject_id"), "label": item.get("subject_id") or Path(local).name,
                "status": "localized", "path": local,
                "media_type": mimetypes.guess_type(local)[0] or "application/octet-stream"})
    # Approved regeneration outputs are shown separately from approved identity baselines.
    regenerated = _read(root, "build/regeneration_results.json")
    for item in regenerated.get("results", []):
        if not isinstance(item, dict):
            continue
        local = _local_media(root, item.get("local_path"))
        if not local:
            continue
        if any(a["path"] == local for a in assets):
            continue
        qc = item.get("technical_qc") or {}
        assets.append({"asset_id": str(item.get("asset_id") or local),
            "job_id": item.get("job_id"), "kind": "keyframe",
            "category": "regenerated_shot", "subject_id": item.get("subject_id"),
            "label": str(item.get("subject_id") or Path(local).name) + " · retry",
            "status": "pending_human_review" if item.get("human_review_status") == "pending" else qc.get("status", "localized"),
            "path": local, "media_type": mimetypes.guess_type(local)[0] or "application/octet-stream",
            "technical_qc": qc, "review_required": True})
    # Approved video clip retries remain a separate review asset; they are never
    # silently inserted into the timeline or treated as approved keyframes.
    video_retries = _read(root, "build/video_regeneration_results.json")
    for item in video_retries.get("results", []):
        if not isinstance(item, dict):
            continue
        local = _local_media(root, item.get("local_path"))
        if not local or any(a["path"] == local for a in assets):
            continue
        qc = item.get("technical_qc") or {}
        assets.append({"asset_id": str(item.get("approval_id") or item.get("job_id") or local),
            "job_id": item.get("job_id"), "kind": "video",
            "category": "regenerated_shot", "subject_id": item.get("shot_id"),
            "label": str(item.get("shot_id") or Path(local).name) + " · video retry",
            "status": "pending_human_review" if item.get("human_review_status") == "pending" else item.get("execution_status", "localized"),
            "path": local, "media_type": mimetypes.guess_type(local)[0] or "video/mp4",
            "technical_qc": qc, "review_required": True})
    voices = _read(root, "approved_voice_cast.json") or _read(root, "voice_cast_recommendations.json")
    voice_assignments = []
    for item in voices.get("assignments", []):
        if isinstance(item, dict):
            profile = item.get("voice_profile") or {}
            voice_assignments.append({"character_id": item.get("character_id"),
                "character_name": item.get("character_name") or item.get("character_id"),
                "voice_id": profile.get("voice_id") or item.get("candidate_voice_id"),
                "status": item.get("approval_status") or profile.get("status", "recommended"),
                "voice_name": profile.get("voice_name") or item.get("candidate_voice_name")})
    review = (_read(root, "build/visual_review_package.json") or _read(root, "visual_review_package.json") or _read(root, "video_review_package.json"))
    # Reflect retry execution state in the review queue so an already
    # consumed approval cannot be presented as an available retry.
    approved = _read(root, "build/approved_regeneration_requests.json")
    execution_by_asset = {}
    for entry in approved.get("approved_requests", []):
        if not isinstance(entry, dict):
            continue
        asset_id = (entry.get("approval") or {}).get("asset_id")
        status = entry.get("execution_status")
        if asset_id and status and status != "approved_not_executed":
            execution_by_asset[str(asset_id)] = status
    queue = review.get("regeneration_queue", []) if isinstance(review, dict) else []
    for queued in queue:
        if not isinstance(queued, dict):
            continue
        execution = execution_by_asset.get(str(queued.get("asset_id", "")))
        if not execution:
            continue
        queued["execution_status"] = execution
        queued["attempts_remaining"] = 0
        queued["status"] = {
            "executed": "retry_executed_pending_review",
            "attempt_failed": "retry_attempt_failed",
            "generated_localization_failed": "generated_output_localization_failed",
            "generated_localization_pending": "generated_output_localization_pending"
        }.get(execution, "retry_resolved")
    appearance_candidates = (_read(root, "build/appearance_candidate_report.json")
                             or _read(root, "appearance_candidate_report.json") or None)
    character_review = (_read(root, "build/character_review_package.json")
                        or _read(root, "character_review_package.json") or None)
    shot_corrections = (_read(root, "build/shot_correction_plan.json")
                        or _read(root, "shot_correction_plan.json") or None)
    consistency = (_read(root, "build/visual_consistency_report.json")
                   or _read(root, "visual_consistency_report.json") or None)
    film_continuity = (_read(root, "build/film_continuity_report.json")
                       or _read(root, "film_continuity_report.json") or None)
    sequence_continuity = (_read(root, "build/sequence_continuity_report.json")
                           or _read(root, "sequence_continuity_report.json") or None)
    consistency_assets = consistency.get("assets", []) if isinstance(consistency, dict) else []
    consistency_by_asset = {str(item.get("asset_id")): item for item in consistency_assets
                            if isinstance(item, dict) and item.get("asset_id")}
    for asset in assets:
        decision = consistency_by_asset.get(str(asset.get("asset_id")))
        if decision is None and asset.get("job_id"):
            decision = consistency_by_asset.get(str(asset["job_id"]))
        if decision:
            asset["visual_consistency"] = decision
    return {"assets": assets, "voice_cast": voice_assignments,
            "review": review, "visual_consistency": consistency,
            "film_continuity": film_continuity,
            "sequence_continuity": sequence_continuity,
            "appearance_candidates": appearance_candidates,
            "character_review": character_review,
            "shot_corrections": shot_corrections,
            "asset_count": len(assets),
            "limitations": ["Only local media files inside the studio directory are previewed.",
                "Voice recommendations are metadata matches; listen to audition files and approve voices yourself.",
                "Regeneration outputs are displayed separately and remain pending human review; they are not automatically promoted to approved identity references.",
                "Unified consistency results are displayed only when a report has been generated; this workspace does not run visual models itself."]}

def resolve_media(root: Path, relative: str) -> tuple[Path, str]:
    candidate = Path(relative)
    if candidate.is_absolute() or not relative:
        raise ValueError("media path must be relative to the studio directory")
    path = (root / candidate).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("media path escapes the studio directory")
    suffix = path.suffix.lower()
    if suffix not in (MEDIA_EXTS | MODEL_EXTS) or not path.is_file():
        raise FileNotFoundError("media file is unavailable or has an unsupported format")
    mime = "model/gltf-binary" if suffix == ".glb" else (
        mimetypes.guess_type(path.name)[0] or "application/octet-stream")
    if suffix not in MODEL_EXTS and not (
        mime.startswith("image/") or mime.startswith("video/") or mime.startswith("audio/")
    ):
        raise ValueError("unsupported media type")
    return path, mime
