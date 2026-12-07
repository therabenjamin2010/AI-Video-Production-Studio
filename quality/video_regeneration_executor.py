"""Human-approved, one-use ComfyUI video-clip regeneration.

The approved keyframe is treated as an immutable input. The executor changes only
the video request prompt when a revised prompt was explicitly approved; all other
request settings and the workflow template are preserved from the approval record.
"""
from __future__ import annotations

import hashlib
import json
import urllib.request
from pathlib import Path
from typing import Any

from generation.video import ComfyUIWorkflowVideoAdapter, VideoGenerationRequest
from generation.video_asset_bridge import localize_video_manifest
from quality.video_qc import inspect_video


def _inside(root: Path, value: str, label: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute():
        path = candidate.resolve()
    else:
        path = (root / candidate).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"{label} must stay inside the studio directory")
    return path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()



def _upload_approved_keyframe(path: Path, filename: str, server: str, timeout: float) -> str:
    """Upload the immutable approved still to ComfyUI's input folder."""
    boundary = "----AIStudioVideoKeyframeBoundary"
    payload = path.read_bytes()
    chunks = [
        f"--{boundary}\\r\\n".encode(),
        (f'Content-Disposition: form-data; name="image"; filename="{filename}"\\r\\n'
         "Content-Type: application/octet-stream\\r\\n\\r\\n").encode(),
        payload, b"\\r\\n",
        f"--{boundary}\\r\\n".encode(),
        b'Content-Disposition: form-data; name="type"\\r\\n\\r\\ninput\\r\\n',
        f"--{boundary}\\r\\n".encode(),
        b'Content-Disposition: form-data; name="overwrite"\\r\\n\\r\\ntrue\\r\\n',
        f"--{boundary}--\\r\\n".encode(),
    ]
    request = urllib.request.Request(server.rstrip("/") + "/upload/image",
        data=b"".join(chunks), headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(f"could not upload the approved keyframe to ComfyUI input: {exc}") from exc
    if result.get("name") != filename or result.get("subfolder"):
        raise RuntimeError("ComfyUI did not preserve the approved keyframe filename in its input root")
    return filename



def execute_approved_video_regeneration(
    root: Path,
    approval_file: str,
    server: str,
    ffprobe: str = "ffprobe",
    timeout: float = 1800,
    poll_interval: float = 2,
    adapter: Any | None = None,
    localizer: Any | None = None,
    inspector: Any | None = None,
    uploader: Any | None = None,
) -> dict[str, Any]:
    """Execute one approved clip retry, localize it, run technical QC and queue review."""
    root = root.resolve()
    approval_path = _inside(root, approval_file, "approval file")
    if not approval_path.is_file():
        raise ValueError("approved video regeneration record does not exist")
    if not server.strip():
        raise ValueError("a reachable local ComfyUI server is required")
    doc = json.loads(approval_path.read_text(encoding="utf-8"))
    if doc.get("approved") is not True or not str(doc.get("reviewer", "")).strip():
        raise ValueError("video regeneration requires explicit human approval and reviewer")
    if doc.get("execution_status") != "approved_not_executed":
        raise ValueError("this video approval has already been consumed or resolved")
    original = doc.get("original_request")
    if not isinstance(original, dict):
        raise ValueError("original video request is missing")
    required = ("job_id", "project_id", "scene_id", "shot_id", "prompt",
                "duration_seconds", "width", "height", "fps", "workflow_template_file",
                "approved_keyframe_file", "reference_image_filename")
    missing = [key for key in required if original.get(key) is None or original.get(key) == ""]
    if missing:
        raise ValueError("original video request is incomplete: " + ", ".join(missing))
    keyframe = _inside(root, str(original["approved_keyframe_file"]), "approved keyframe")
    template_path = _inside(root, str(original["workflow_template_file"]), "workflow template")
    if not keyframe.is_file() or not template_path.is_file():
        raise ValueError("approved keyframe and workflow template must both exist")
    expected_hash = original.get("approved_keyframe_sha256")
    actual_hash = _sha256(keyframe)
    if expected_hash and expected_hash != actual_hash:
        raise ValueError("approved keyframe changed after approval; create a fresh review and approval")
    template = json.loads(template_path.read_text(encoding="utf-8"))
    request_data = dict(original)
    revised = doc.get("revised_prompt")
    if revised is not None:
        if not isinstance(revised, str) or not revised.strip():
            raise ValueError("revised_prompt must be non-empty when supplied")
        request_data["prompt"] = revised.strip()
    request = VideoGenerationRequest(
        job_id="retry-" + str(original["job_id"]),
        project_id=str(original["project_id"]), scene_id=str(original["scene_id"]),
        shot_id=str(original["shot_id"]), prompt=str(request_data["prompt"]),
        negative_prompt=str(original.get("negative_prompt", "")),
        duration_seconds=float(original["duration_seconds"]),
        width=int(original["width"]), height=int(original["height"]), fps=int(original["fps"]),
        seed=original.get("seed"),
        reference_asset_ids=tuple(original.get("reference_asset_ids", [])),
        reference_image_filename=str(original["reference_image_filename"]),
        consistency_profile_id=original.get("consistency_profile_id"),
    )
    request.validate()
    engine = adapter or ComfyUIWorkflowVideoAdapter(
        template, server=server, timeout=timeout, poll_interval=poll_interval,
        model_name=original.get("model_name"))
    if getattr(engine, "name", None) != "comfyui-workflow":
        raise ValueError("approved video regeneration requires the real ComfyUI workflow adapter")
    # Consume approval before inference: a crash or GPU failure cannot replay it.
    doc["execution_status"] = "attempt_started"
    doc["execution_job_id"] = request.job_id
    doc["approved_keyframe_sha256_at_execution"] = actual_hash
    doc["keyframe_upload_status"] = "pending"
    approval_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        uploaded_name = (uploader or _upload_approved_keyframe)(
            keyframe, str(original["reference_image_filename"]), server, min(timeout, 120))
        request = VideoGenerationRequest(**{**request.to_dict(),
            "reference_asset_ids": tuple(request.reference_asset_ids),
            "reference_image_filename": uploaded_name})
        request.validate()
        doc["keyframe_upload_status"] = "uploaded_to_comfyui_input"
        approval_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
        result = engine.generate(request).to_dict()
    except Exception as exc:
        result = {"job_id": request.job_id, "backend": "comfyui-workflow",
                  "status": "failed", "output_uri": None, "message": str(exc)}
    succeeded = result.get("status") in {"succeeded", "success"} and bool(result.get("output_uri"))
    doc["execution_result"] = result
    doc["execution_status"] = "generated_localization_pending" if succeeded else "attempt_failed"
    approval_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    local_path = None
    qc = None
    localization_error = None
    if succeeded:
        try:
            manifest = {"project_id": request.project_id,
                "requests": [request.to_dict()], "results": [result]}
            bridge = (localizer or localize_video_manifest)(
                manifest, server, root / "build/regenerated_video_clips", timeout=min(timeout, 300))
            localized = next((x for x in bridge.get("results", [])
                              if x.get("job_id") == request.job_id), None)
            if not localized or not localized.get("downloaded_locally"):
                raise RuntimeError("ComfyUI clip could not be localized")
            local_path = Path(localized["output_uri"]).resolve()
            if not local_path.is_relative_to(root):
                raise ValueError("localized video output escaped the studio directory")
            qc = (inspector or inspect_video)(local_path, ffprobe=ffprobe)
            doc["execution_status"] = "executed_pending_human_review"
        except Exception as exc:
            localization_error = str(exc)
            doc["execution_status"] = "generated_localization_failed"
    doc["local_output_file"] = str(local_path) if local_path else None
    doc["technical_qc"] = qc
    doc["human_review_status"] = "pending" if local_path else "not_ready"
    approval_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    results_path = root / "build/video_regeneration_results.json"
    previous = json.loads(results_path.read_text(encoding="utf-8")) if results_path.is_file() else {
        "schema_version": "1.0.0", "project_id": request.project_id, "results": []}
    previous["results"] = [x for x in previous.get("results", [])
        if x.get("approval_id") != doc.get("approval_id")] + [{
            "approval_id": doc.get("approval_id"), "job_id": request.job_id,
            "shot_id": request.shot_id, "original_job_id": original["job_id"],
            "prompt_source": "human_approved_revision" if revised else "original_approved_prompt",
            "output_uri": result.get("output_uri"), "local_path": str(local_path) if local_path else None,
            "generation_status": result.get("status"), "execution_status": doc["execution_status"],
            "technical_qc": qc, "localization_error": localization_error,
            "approved_keyframe_file": str(keyframe.relative_to(root)),
            "approved_keyframe_sha256": actual_hash,
            "review_required": True, "human_review_status": doc["human_review_status"]}]
    results_path.parent.mkdir(parents=True, exist_ok=True)
    results_path.write_text(json.dumps(previous, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if not succeeded:
        raise RuntimeError("Approved video attempt failed and was consumed: " + str(result.get("message", "")))
    if localization_error:
        raise RuntimeError("Video generation succeeded but localization/QC failed; approval consumed: " + localization_error)
    return {"job_id": request.job_id, "execution_status": doc["execution_status"],
            "local_path": str(local_path), "technical_qc": qc,
            "result_path": "build/video_regeneration_results.json",
            "message": "Video retry generated and localized. Technical QC is recorded; human visual review is still required."}


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Execute one human-approved ComfyUI video clip retry.")
    parser.add_argument("approval_file", type=Path)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--timeout", type=float, default=1800)
    parser.add_argument("--poll-interval", type=float, default=2)
    args = parser.parse_args()
    result = execute_approved_video_regeneration(args.root, str(args.approval_file),
        args.server, args.ffprobe, args.timeout, args.poll_interval)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
