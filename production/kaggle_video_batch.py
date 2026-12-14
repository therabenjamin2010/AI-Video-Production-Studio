"""Build a portable, approval-checked ZIP for one Kaggle video batch.

The exporter never starts inference. It includes only jobs with a valid, matching
human approval, their exact workflow templates, and explicitly localized reference
images. It deliberately refuses incomplete reference handoffs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from generation.video import VideoGenerationRequest, build_bound_workflow


def _inside(root: Path, value: str, label: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute():
        raise ValueError(f"{label} must be project-relative")
    resolved = (root / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"{label} escapes the project directory")
    if not resolved.is_file():
        raise FileNotFoundError(f"{label} does not exist: {value}")
    return resolved


def _fingerprint(record: dict[str, Any]) -> str:
    keys = ("job_id", "engine", "server", "model_path", "prompt", "project_id",
            "scene_id", "shot_id", "workflow_template_path",
            "workflow_template_sha256", "request", "shot_metadata")
    payload = {key: record.get(key) for key in keys}
    return hashlib.sha256(json.dumps(payload, sort_keys=True,
        separators=(",", ":")).encode()).hexdigest()


def export_kaggle_video_batch(root: str | Path, project_id: str,
                              output_path: str = "build/kaggle-batch/video-batch.zip") -> dict[str, Any]:
    project = Path(root).resolve()
    if not project_id or len(project_id) > 64:
        raise ValueError("a valid project_id is required")
    target_rel = PurePosixPath(output_path)
    if target_rel.is_absolute() or ".." in target_rel.parts:
        raise ValueError("output_path must be a safe project-relative path")
    jobs_dir = _inside(project, "build/generation-jobs", "generation jobs directory") if (project / "build/generation-jobs").is_file() else project / "build/generation-jobs"
    if not jobs_dir.is_dir():
        raise FileNotFoundError("No generation jobs directory exists")
    selected = []
    for job_file in sorted(jobs_dir.glob("*.json")):
        try:
            job = json.loads(job_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(job, dict) or job.get("engine") != "video" or job.get("project_id") != project_id:
            continue
        if job.get("status") not in {"approved", "queued", "running", "succeeded"}:
            continue
        approval_info = job.get("approval") or {}
        approval_rel = approval_info.get("approval_file")
        if not approval_rel:
            raise ValueError(f"Job {job.get('job_id')} has no approval record")
        approval_path = _inside(project, approval_rel, "approval file")
        approval = json.loads(approval_path.read_text(encoding="utf-8"))
        if (approval.get("approved") is not True or approval.get("job_id") != job.get("job_id")
                or approval.get("job_sha256") != _fingerprint(job)):
            raise ValueError(f"Job {job.get('job_id')} approval is invalid or no longer matches the job")
        template_rel = job.get("workflow_template_path")
        template_path = _inside(project, str(template_rel or ""), "workflow template")
        digest = hashlib.sha256(template_path.read_bytes()).hexdigest()
        if digest != job.get("workflow_template_sha256"):
            raise ValueError(f"Job {job.get('job_id')} workflow template changed after preparation")
        template = json.loads(template_path.read_text(encoding="utf-8"))
        if not isinstance(template, dict) or not isinstance(template.get("workflow"), dict):
            raise ValueError(f"Job {job.get('job_id')} has an invalid ComfyUI API workflow")
        metadata = job.get("shot_metadata") or {}
        request_data = job.get("request") or {}
        # Validate the same explicit dotted-path bindings used by the Studio's
        # ComfyUI adapter before packaging. This catches incompatible templates
        # before a remote GPU session is started.
        request = VideoGenerationRequest(
            job_id=str(job.get("job_id")), project_id=project_id,
            scene_id=str(job.get("scene_id") or "scene"),
            shot_id=str(job.get("shot_id") or job.get("job_id")),
            prompt=str(job.get("prompt") or ""),
            negative_prompt=str(request_data.get("negative_prompt") or ""),
            duration_seconds=float(request_data.get("duration_seconds", 5.0)),
            width=int(request_data.get("width", 832)),
            height=int(request_data.get("height", 480)),
            fps=int(request_data.get("fps", 24)),
            seed=request_data.get("seed"),
            reference_image_filename=metadata.get("reference_image_filename"),
        )
        try:
            build_bound_workflow(template, request)
        except (TypeError, ValueError, KeyError) as exc:
            raise ValueError(f"Job {job.get('job_id')} workflow bindings are incompatible with the Studio adapter: {exc}") from exc
        node_classes = sorted({str(node.get("class_type")) for node in template["workflow"].values()
                               if isinstance(node, dict) and node.get("class_type")})
        model_requirements = []
        for node_id, node in template["workflow"].items():
            if not isinstance(node, dict):
                continue
            inputs = node.get("inputs") or {}
            for field, value in inputs.items():
                if isinstance(value, str) and (field.endswith("_name") or field in {"model_name"}):
                    model_requirements.append({
                        "node_id": str(node_id), "node_class": node.get("class_type"),
                        "input": field, "value": value,
                    })
        model_requirements.sort(key=lambda item: (item["node_id"], item["input"]))
        ref_name = metadata.get("reference_image_filename")
        ref_rel = metadata.get("reference_local_path") or metadata.get("reference_asset_path")
        if ref_name and not ref_rel:
            # The existing reference-transfer stage stores the downloaded image
            # under build/shot_reference_images and records only the ComfyUI
            # filename in the job metadata. Resolve that established layout.
            safe_name = Path(str(ref_name)).name
            if safe_name != str(ref_name) or safe_name in {"", ".", ".."}:
                raise ValueError(f"Job {job.get('job_id')} has an unsafe reference filename")
            candidate = project / "build/shot_reference_images" / safe_name
            if candidate.is_file():
                ref_rel = candidate.relative_to(project).as_posix()
            else:
                raise ValueError(f"Job {job.get('job_id')} reference image is not localized; expected it in build/shot_reference_images")
        reference = _inside(project, str(ref_rel), "reference image") if ref_rel else None
        selected.append((job, template_path, reference, Path(ref_name).name if ref_name else None))
    if not selected:
        raise ValueError(f"No approved video jobs found for project {project_id}")
    destination = project / Path(*target_rel.parts)
    destination.parent.mkdir(parents=True, exist_ok=True)
    manifest_jobs = []
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for job, template_path, reference, ref_name in selected:
            job_id = str(job.get("job_id") or "")
            if not job_id or Path(job_id).name != job_id or job_id in {".", ".."} or "/" in job_id or "\\" in job_id:
                raise ValueError("Video job ID must be a safe filename segment")
            template_arc = f"workflows/{job_id}.json"
            archive.write(template_path, template_arc)
            reference_arc = None
            if reference:
                suffix = reference.suffix.lower()
                if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
                    raise ValueError(f"Job {job_id} reference image has unsupported extension")
                reference_arc = f"references/{job_id}{suffix}"
                archive.write(reference, reference_arc)
            manifest_jobs.append({
                "job_id": job_id, "project_id": project_id, "scene_id": job.get("scene_id"),
                "shot_id": job.get("shot_id"), "prompt": job.get("prompt"),
                "negative_prompt": (job.get("request") or {}).get("negative_prompt", ""),
                "width": (job.get("request") or {}).get("width"),
                "height": (job.get("request") or {}).get("height"),
                "fps": (job.get("request") or {}).get("fps"),
                "duration_seconds": (job.get("request") or {}).get("duration_seconds"),
                "seed": (job.get("request") or {}).get("seed"),
                "model_path": job.get("model_path"), "workflow": template_arc,
                "workflow_sha256": job.get("workflow_template_sha256"),
                "reference_image_filename": ref_name, "reference_archive_path": reference_arc,
                "required_node_classes": node_classes,
                "model_requirements": model_requirements,
                "status_at_export": job.get("status"),
            })
        manifest = {
            "schema_version": "1.0.0", "package_type": "studio_kaggle_video_batch",
            "project_id": project_id, "job_count": len(manifest_jobs),
            "jobs": manifest_jobs,
            "execution_note": "Package only. No inference has been run by the exporter.",
        }
        archive.writestr("batch_manifest.json", json.dumps(manifest, indent=2) + "\n")
        archive.writestr("README.txt",
            "AI Video Production Studio - Kaggle batch package\n"
            "Contains approved job prompts, exact ComfyUI API workflow templates, and localized references.\n"
            "The receiving runner must validate model/custom-node availability before inference.\n")
    return {"output_path": str(destination.relative_to(project)), "job_count": len(manifest_jobs),
            "reference_count": sum(1 for item in manifest_jobs if item["reference_archive_path"]),
            "package_created": True, "inference_started": False}


def main() -> None:
    parser = argparse.ArgumentParser(description="Export approved Studio video jobs for Kaggle.")
    parser.add_argument("--project-root", type=Path, default=Path("."))
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--output", default="build/kaggle-batch/video-batch.zip")
    args = parser.parse_args()
    result = export_kaggle_video_batch(args.project_root, args.project_id, args.output)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
