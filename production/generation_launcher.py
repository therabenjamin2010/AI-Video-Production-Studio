"""Human-approved local ComfyUI generation queue with persistent job status."""
from __future__ import annotations

import hashlib
import json
import re
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from generation.comfyui import ComfyUIImageAdapter
from generation.image import ImageGenerationRequest
from generation.video import ComfyUIWorkflowVideoAdapter, VideoGenerationRequest, build_bound_workflow
from generation.video_asset_bridge import localize_video_manifest
from production.pre_generation_readiness import assess_pre_generation_readiness
from production.smoke_tests import _comfy_server_url, _inventory_model, inspect_comfyui

_JOB_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_ACTIVE: dict[str, threading.Thread] = {}
_LOCK = threading.RLock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_path(root: Path, value: str, label: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute():
        raise ValueError(f"{label} must be project-relative")
    resolved = (root / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"{label} escapes the project directory")
    return resolved


def _job_path(root: Path, job_id: str) -> Path:
    if not isinstance(job_id, str) or not _JOB_ID.fullmatch(job_id):
        raise ValueError("job_id must use 1-64 letters, numbers, underscores or hyphens")
    return _safe_path(root, f"build/generation-jobs/{job_id}.json", "job record")


def _read_job(root: Path, job_id: str) -> tuple[Path, dict[str, Any]]:
    path = _job_path(root, job_id)
    if not path.is_file():
        raise ValueError("generation job does not exist")
    record = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(record, dict):
        raise ValueError("generation job record is malformed")
    return path, record


def _job_fingerprint(record: dict[str, Any]) -> str:
    immutable = {key: record.get(key) for key in ("job_id", "engine", "video_backend", "server", "model_path", "prompt",
        "project_id", "scene_id", "shot_id", "workflow_template_path", "workflow_template_sha256", "request", "quality_mode", "shot_metadata")}
    return hashlib.sha256(json.dumps(immutable, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _write(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def _localize_image(uri: str, server: str, destination: Path, timeout: float = 300) -> dict[str, Any]:
    parsed = urllib.parse.urlsplit(uri)
    base = urllib.parse.urlsplit(server)
    if (parsed.scheme, parsed.netloc) != (base.scheme, base.netloc):
        raise ValueError("image output URL must use the configured ComfyUI server origin")
    query = urllib.parse.parse_qs(parsed.query)
    filename = Path(query.get("filename", [""])[0]).name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
        raise ValueError("ComfyUI image output has an unsupported filename extension")
    with urllib.request.urlopen(uri, timeout=timeout) as response:
        payload = response.read(30 * 1024 * 1024 + 1)
    if not payload or len(payload) > 30 * 1024 * 1024:
        raise ValueError("image output is empty or exceeds the 30 MB limit")
    signatures = {".png": payload.startswith(b"\x89PNG\r\n\x1a\n"),
                  ".jpg": payload.startswith(b"\xff\xd8\xff"),
                  ".jpeg": payload.startswith(b"\xff\xd8\xff"),
                  ".webp": len(payload) >= 12 and payload[:4] == b"RIFF" and payload[8:12] == b"WEBP"}
    if not signatures[suffix]:
        raise ValueError("downloaded image signature does not match its extension")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination = destination.with_suffix(suffix)
    destination.write_bytes(payload)
    return {"path": str(destination.relative_to(destination.parents[2])),
            "size_bytes": len(payload), "source_uri": uri}


def _seed_value(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 2**31 - 1:
        raise ValueError("seed must be an integer between 0 and 2147483647")
    return value


def _checkpoint_name(project: Path, model_path: str, server: str) -> str:
    model = _inventory_model(project, model_path, {"image_checkpoint", "checkpoint"})
    path: Path = model["_resolved_path"]
    checkpoint_root = next((parent for parent in path.parents if parent.name.lower() == "checkpoints"), None)
    if checkpoint_root is None:
        raise ValueError("image model must be inside a ComfyUI checkpoints folder")
    checkpoint = path.relative_to(checkpoint_root).as_posix()
    inspection = inspect_comfyui(server)
    if not inspection.get("checkpoint_loader_available") or checkpoint not in inspection.get("installed_checkpoints", []):
        raise ValueError("selected image checkpoint is not advertised by the connected ComfyUI instance")
    return checkpoint


def prepare_generation_job(root: str | Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and persist a job; never generates until separately approved and executed."""
    project = Path(root).resolve()
    if not isinstance(payload, dict):
        raise ValueError("job payload must be an object")
    job_id = str(payload.get("job_id", "")).strip()
    path = _job_path(project, job_id)
    if path.exists():
        raise ValueError("job_id already exists; use a new unique ID")
    engine = payload.get("engine")
    if engine not in {"image", "video"}:
        raise ValueError("engine must be image or video")
    backend = str(payload.get("video_backend", "comfyui-workflow")) if engine == "video" else "comfyui"
    if engine == "video" and backend not in {"comfyui-workflow", "svd-xt-diffusers"}:
        raise ValueError("video_backend must be comfyui-workflow or svd-xt-diffusers")
    server = _comfy_server_url(str(payload.get("server", "http://127.0.0.1:8188"))) if backend != "svd-xt-diffusers" else ""
    model_path = str(payload.get("model_path", "")).strip()
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 5000:
        raise ValueError("prompt must contain 1-5000 characters")
    if not model_path and not (engine == "video" and backend == "svd-xt-diffusers"):
        raise ValueError("an exact inventoried model_path is required")
    if engine == "image":
        checkpoint_name = _checkpoint_name(project, model_path, server)
        model = _inventory_model(project, model_path, {"image_checkpoint", "checkpoint"})
        width, height = int(payload.get("width", 1024)), int(payload.get("height", 1024))
        if not 64 <= width <= 4096 or not 64 <= height <= 4096:
            raise ValueError("image dimensions must be between 64 and 4096")
        template_path, template_sha256 = None, None
        request = {"width": width, "height": height, "negative_prompt": str(payload.get("negative_prompt", "")),
                   "seed": _seed_value(payload.get("seed")), "steps": int(payload.get("steps", 24))}
        if not 1 <= request["steps"] <= 150:
            raise ValueError("image steps must be between 1 and 150")
        model_name = model.get("path", model_path)
        request["checkpoint_name"] = checkpoint_name
    else:
        quality_mode = str(payload.get("quality_mode", "balanced"))
        if quality_mode not in {"balanced", "maximum"}:
            raise ValueError("quality_mode must be balanced or maximum")
        width, height = int(payload.get("width", 1024)), int(payload.get("height", 576))
        fps, duration = int(payload.get("fps", 7)), float(payload.get("duration_seconds", 25 / 7))
        request = {"width": width, "height": height, "fps": fps, "duration_seconds": duration,
                   "negative_prompt": str(payload.get("negative_prompt", "")), "seed": _seed_value(payload.get("seed"))}
        reference_image_path = str(payload.get("reference_image_path", "")).strip()
        image_file = None
        if reference_image_path:
            image_file = _safe_path(project, reference_image_path, "reference image")
            if not image_file.is_file() or image_file.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"} or image_file.stat().st_size > 25 * 1024 * 1024:
                raise ValueError("reference image must be an existing project-relative PNG/JPG/JPEG/WebP file no larger than 25 MiB")
            request["reference_image_path"] = reference_image_path
        if backend == "svd-xt-diffusers":
            if image_file is None:
                raise ValueError("SVD XT is image-to-video only and requires a reference image.")
            if quality_mode != "balanced":
                raise ValueError("SVD XT currently supports Balanced Quality & Speed only.")
            if (width, height, fps) != (1024, 576, 7) or abs(duration - (25 / 7)) > 0.01:
                raise ValueError("SVD XT uses its verified fixed profile: 1024×576, 25 frames, 7 FPS (3.57 seconds).")
            if not model_path:
                model_path = "stabilityai/stable-video-diffusion-img2vid-xt-1-1 (local cache only)"
            model_name = model_path
            template_path, template_sha256 = None, None
            request["duration_seconds"] = 25 / 7
        else:
            if not model_path:
                raise ValueError("an exact inventoried video model_path is required")
            model = _inventory_model(project, model_path, {"video_model"})
            template_rel = str(payload.get("workflow_template_path", "")).strip()
            template_file = _safe_path(project, template_rel, "workflow template")
            if not template_file.is_file() or template_file.stat().st_size > 2 * 1024 * 1024:
                raise ValueError("workflow template must exist inside the project and be at most 2 MB")
            template = json.loads(template_file.read_text(encoding="utf-8"))
            if not isinstance(template, dict) or not isinstance(template.get("workflow"), dict):
                raise ValueError("workflow template must contain an API workflow object")
            template_sha256 = hashlib.sha256(template_file.read_bytes()).hexdigest()
            template_path = template_rel
            readiness = assess_pre_generation_readiness(project, template_rel, server)
            if readiness["status"] != "smoke_test_passed":
                raise ValueError("video job blocked: pre-generation readiness must be smoke_test_passed; current status is " + readiness["status"])
            if quality_mode == "maximum":
                stages = readiness.get("stages", {})
                if (stages.get("workflow_validation", {}).get("status") != "passed"
                        or stages.get("model_matching", {}).get("status") != "compatible"
                        or stages.get("hardware_advice", {}).get("status") != "measured_gpu_heuristic"):
                    raise ValueError("Maximum Quality is blocked: validated workflow, exact model matching and measured GPU readiness are required")
            validation_request = VideoGenerationRequest(
                job_id=job_id, project_id=str(payload.get("project_id", "studio-project")),
                scene_id=str(payload.get("scene_id", "scene-1")), shot_id=str(payload.get("shot_id", job_id)),
                prompt=prompt.strip(), negative_prompt=request["negative_prompt"], duration_seconds=duration,
                width=width, height=height, fps=fps, seed=request["seed"],
                reference_image_path=str(image_file) if image_file else None, quality_mode=quality_mode)
            build_bound_workflow(template, validation_request)
            if readiness["workflow_template_sha256"] != template_sha256:
                raise ValueError("workflow template changed during readiness assessment; rerun the check")
            matching = readiness.get("stages", {}).get("model_matching", {})
            selected_name = Path(model_path).name
            selector_matches = [selector for selector in matching.get("selectors", [])
                if selector.get("workflow_value") == selected_name or any(
                    match.get("path") == model_path or Path(str(match.get("path", ""))).name == selected_name
                    for match in selector.get("inventory_matches", []))]
            if not selector_matches:
                raise ValueError("selected video model is not an exact model selector in the validated workflow")
            smoke = readiness.get("stages", {}).get("video_smoke_test", {})
            if smoke.get("model_path") != model_path:
                raise ValueError("the successful smoke test used a different model path; rerun it with the selected model")
            model_name = model.get("path", model_path)
    record = {
        "schema_version": "1.0.0", "job_id": job_id, "engine": engine,
        "status": "awaiting_approval", "created_at": _now(), "updated_at": _now(),
        "server": server, "model_path": model_path, "model_name": model_name,
        "prompt": prompt.strip(), "project_id": str(payload.get("project_id", "studio-project")),
        "scene_id": str(payload.get("scene_id", "scene-1")), "shot_id": str(payload.get("shot_id", job_id)),
        "video_backend": backend if engine == "video" else None,
        "workflow_template_path": template_path, "workflow_template_sha256": template_sha256,
        "quality_mode": quality_mode if engine == "video" else None,
        "request": request, "shot_metadata": payload.get("shot_metadata") if isinstance(payload.get("shot_metadata"), dict) else {}, "approval": None, "attempts": 0, "result": None,
        "progress": {"stage": "awaiting_human_approval", "message": "No generation has started."},
        "history": [{"at": _now(), "status": "awaiting_approval"}],
    }
    _write(path, record)
    return {"job": record, "message": "Job prepared only. A named human reviewer must approve it before execution."}


def approve_generation_job(root: str | Path, job_id: str, reviewer: str,
                           approval_id: str) -> dict[str, Any]:
    project = Path(root).resolve()
    path, record = _read_job(project, job_id)
    if record.get("status") != "awaiting_approval" or record.get("approval"):
        raise ValueError("job is not awaiting approval or already has an approval")
    if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer) > 120:
        raise ValueError("a named reviewer is required")
    if not isinstance(approval_id, str) or not _JOB_ID.fullmatch(approval_id):
        raise ValueError("approval_id must use 1-64 letters, numbers, underscores or hyphens")
    approval_path = _safe_path(project, f"approvals/generation/{approval_id}.json", "approval file")
    if approval_path.exists():
        raise ValueError("approval_id already exists")
    approval = {"approval_id": approval_id, "job_id": job_id, "reviewer": reviewer.strip(),
                "approved": True, "approved_at": _now(), "execution_status": "approved_not_executed",
                "job_sha256": _job_fingerprint(record)}
    _write(approval_path, approval)
    record["approval"] = {"approval_id": approval_id, "reviewer": reviewer.strip(),
                          "approval_file": str(approval_path.relative_to(project))}
    record["status"] = "approved"
    record["updated_at"] = _now()
    record["progress"] = {"stage": "approved", "message": "Human approval recorded; generation has not started."}
    record["history"].append({"at": _now(), "status": "approved", "reviewer": reviewer.strip()})
    _write(path, record)
    return {"job": record, "approval": approval}


def _record_progress(project: Path, job_id: str, event: dict[str, Any]) -> None:
    try:
        path, current = _read_job(project, job_id)
        current["progress"] = dict(event)
        current["updated_at"] = _now()
        _write(path, current)
    except (OSError, ValueError, json.JSONDecodeError):
        # A progress-reporting problem must not terminate a valid inference job.
        return


def _worker(project: Path, job_id: str, approval_path: Path) -> None:
    path, record = _read_job(project, job_id)
    approval = json.loads(approval_path.read_text(encoding="utf-8"))
    try:
        if approval.get("approved") is not True or approval.get("execution_status") != "attempt_started":
            raise ValueError("approval is not in the one-use execution state")
        record["progress"] = {"stage": "submitting", "message": "Submitting the approved request to local ComfyUI."}
        _write(path, record)
        request_data = record["request"]
        if record["engine"] == "image":
            image_request = ImageGenerationRequest(
                job_id=job_id, project_id=record["project_id"], asset_id=job_id,
                subject_type="shot", subject_id=record["shot_id"], prompt=record["prompt"],
                negative_prompt=request_data["negative_prompt"], width=request_data["width"],
                height=request_data["height"], seed=request_data["seed"],
                reference_asset_ids=tuple(record.get("shot_metadata", {}).get("reference_asset_ids", [])),
                reference_image_filename=record.get("shot_metadata", {}).get("reference_image_filename"))
            adapter = ComfyUIImageAdapter(server=record["server"], checkpoint=request_data["checkpoint_name"],
                steps=request_data["steps"], timeout=1800, poll_interval=2,
                progress_callback=lambda event: _record_progress(project, job_id, event))
            result = adapter.generate(image_request).to_dict()
            if result.get("status") not in {"succeeded", "success"} or not result.get("output_uri"):
                raise RuntimeError(result.get("message", "ComfyUI image generation did not return an output"))
            _record_progress(project, job_id, {"stage": "localizing_output", "message": "Downloading and validating the generated image."})
            local = _localize_image(result["output_uri"], record["server"],
                                    project / "build/generated_images" / job_id)
            result["local_output"] = local
        else:
            backend = record.get("video_backend", "comfyui-workflow")
            template = None
            if backend == "comfyui-workflow":
                template_file = _safe_path(project, record["workflow_template_path"], "workflow template")
                if hashlib.sha256(template_file.read_bytes()).hexdigest() != record["workflow_template_sha256"]:
                    raise ValueError("workflow template changed after approval; create a new job and approval")
                template = json.loads(template_file.read_text(encoding="utf-8"))
            video_request = VideoGenerationRequest(
                job_id=job_id, project_id=record["project_id"], scene_id=record["scene_id"],
                shot_id=record["shot_id"], prompt=record["prompt"],
                negative_prompt=request_data["negative_prompt"],
                duration_seconds=request_data["duration_seconds"], width=request_data["width"],
                height=request_data["height"], fps=request_data["fps"], seed=request_data["seed"],
                reference_asset_ids=tuple(record.get("shot_metadata", {}).get("reference_asset_ids", [])),
                reference_image_filename=request_data.get("reference_image_filename") or record.get("shot_metadata", {}).get("reference_image_filename"),
                reference_image_asset_id=record.get("shot_metadata", {}).get("selected_reference_asset_id"),
                reference_image_path=str(_safe_path(project, request_data["reference_image_path"], "reference image")) if request_data.get("reference_image_path") else None,
                quality_mode=record.get("quality_mode", "balanced"))
            if backend == "svd-xt-diffusers":
                from generation.svd_xt_adapter import StableVideoDiffusionXTAdapter
                adapter = StableVideoDiffusionXTAdapter(
                    output_dir=project / "build/generated_video",
                    progress_callback=lambda event: _record_progress(project, job_id, event))
                result = adapter.generate(video_request).to_dict()
                result["local_output"] = {"path": str(Path(result["output_uri"]).relative_to(project))}
            else:
                adapter = ComfyUIWorkflowVideoAdapter(template, server=record["server"],
                    timeout=1800, poll_interval=2, model_name=record["model_name"],
                    progress_callback=lambda event: _record_progress(project, job_id, event))
                result = adapter.generate(video_request).to_dict()
                if result.get("status") not in {"succeeded", "success"} or not result.get("output_uri"):
                    raise RuntimeError(result.get("message", "ComfyUI video generation did not return an output"))
                _record_progress(project, job_id, {"stage": "localizing_output", "message": "Downloading the generated video into the project workspace."})
                manifest = {"project_id": record["project_id"], "requests": [video_request.to_dict()],
                            "results": [result]}
                localized = localize_video_manifest(manifest, record["server"],
                    project / "build/generated_video", timeout=300)
                item = next((x for x in localized["results"] if x.get("job_id") == job_id), None)
                if not item or not item.get("downloaded_locally"):
                    raise RuntimeError("ComfyUI video output could not be localized")
                result["local_output"] = item.get("output_uri")
        record["result"] = result
        record["status"] = "succeeded"
        record["progress"] = {"stage": "completed", "message": "Generation completed and output saved locally."}
    except Exception as exc:
        record["status"] = "failed"
        record["error"] = str(exc)[:3000]
        record["progress"] = {"stage": "failed", "message": "Generation failed; this approval cannot be replayed."}
    finally:
        approval["execution_status"] = "consumed" if record["status"] == "succeeded" else "attempt_failed_consumed"
        approval["execution_finished_at"] = _now()
        _write(approval_path, approval)
        record["updated_at"] = _now()
        record["history"].append({"at": _now(), "status": record["status"]})
        _write(path, record)


def execute_approved_generation_job(root: str | Path, job_id: str) -> dict[str, Any]:
    """Consume approval and start a background worker; approval is never replayable."""
    project = Path(root).resolve()
    path, record = _read_job(project, job_id)
    with _LOCK:
        # Persisted state is authoritative. A worker may have written its
        # terminal status just before its thread exits; in that brief window
        # the stale thread entry must not mask the consumed-approval response.
        if record.get("status") != "approved" or not record.get("approval"):
            raise ValueError("generation requires an approved job")
        if job_id in _ACTIVE and _ACTIVE[job_id].is_alive():
            raise ValueError("generation job is already running")
        approval_path = _safe_path(project, record["approval"]["approval_file"], "approval file")
        approval = json.loads(approval_path.read_text(encoding="utf-8"))
        if approval.get("approved") is not True or approval.get("execution_status") != "approved_not_executed":
            raise ValueError("approval is missing, invalid or already consumed")
        if approval.get("job_id") != job_id:
            raise ValueError("approval does not belong to this job")
        if approval.get("job_sha256") != _job_fingerprint(record):
            raise ValueError("job request changed after approval; prepare and approve a new job")
        if record["engine"] == "video" and record.get("video_backend", "comfyui-workflow") == "comfyui-workflow":
            template = _safe_path(project, record["workflow_template_path"], "workflow template")
            if hashlib.sha256(template.read_bytes()).hexdigest() != record["workflow_template_sha256"]:
                raise ValueError("workflow template changed after approval; create a new job")
        approval["execution_status"] = "attempt_started"
        approval["execution_started_at"] = _now()
        _write(approval_path, approval)
        record["status"] = "running"
        record["attempts"] = int(record.get("attempts", 0)) + 1
        record["updated_at"] = _now()
        record["progress"] = {"stage": "queued", "message": "Approved generation worker queued."}
        record["history"].append({"at": _now(), "status": "running"})
        _write(path, record)
        worker = threading.Thread(target=_worker, args=(project, job_id, approval_path),
                                  name="generation-" + job_id, daemon=True)
        _ACTIVE[job_id] = worker
        worker.start()
    return {"job": record, "message": "Approval consumed. Generation started in the background; poll job status for completion."}


def get_generation_job(root: str | Path, job_id: str) -> dict[str, Any]:
    project = Path(root).resolve()
    path, record = _read_job(project, job_id)
    if record.get("status") == "running":
        with _LOCK:
            # Re-read after acquiring the lock. The worker may have persisted a
            # terminal result between our first read and this lock acquisition;
            # using the stale snapshot here could overwrite "failed"/"succeeded"
            # with "interrupted".
            path, record = _read_job(project, job_id)
            if record.get("status") == "running":
                worker = _ACTIVE.get(job_id)
                if worker is None or not worker.is_alive():
                    record["status"] = "interrupted"
                    record["progress"] = {"stage": "interrupted", "message": "The server restarted or worker ended before a final status was saved. Do not replay the consumed approval."}
                    record["updated_at"] = _now()
                    record["history"].append({"at": _now(), "status": "interrupted"})
                    _write(path, record)
    return record


def list_generation_jobs(root: str | Path, limit: int = 50) -> list[dict[str, Any]]:
    project = Path(root).resolve()
    folder = project / "build/generation-jobs"
    if not folder.is_dir():
        return []
    files = sorted(folder.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)[:max(1, min(limit, 100))]
    output = []
    for item in files:
        try:
            record = json.loads(item.read_text(encoding="utf-8"))
            if isinstance(record, dict):
                output.append(get_generation_job(project, str(record.get("job_id", ""))))
        except (OSError, json.JSONDecodeError):
            continue
    return output
