"""Execute an exported Studio video batch against an already-running ComfyUI instance.

This runner does not install ComfyUI, custom nodes, or model weights. It performs
live preflight first, then runs each approved workflow, downloads its video,
and records technical QC. Missing dependencies fail closed.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
import time
from urllib.parse import urlparse
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any


from generation.video import (
    ComfyUIWorkflowVideoAdapter,
    VideoGenerationRequest,
)
from quality.video_qc import inspect_video


def _safe_extract(archive: zipfile.ZipFile, destination: Path) -> None:
    root = destination.resolve()
    for member in archive.infolist():
        name = PurePosixPath(member.filename)
        mode = member.external_attr >> 16
        if name.is_absolute() or ".." in name.parts or not name.parts or "\\" in member.filename:
            raise ValueError(f"Unsafe path in batch archive: {member.filename}")
        if mode and (mode & 0o170000) == 0o120000:
            raise ValueError(f"Symbolic links are not allowed in batch archive: {member.filename}")
        target = (root / Path(*name.parts)).resolve()
        if not target.is_relative_to(root):
            raise ValueError(f"Archive member escapes extraction directory: {member.filename}")
    archive.extractall(destination)


def _combo_options(spec: Any) -> list[Any] | None:
    if isinstance(spec, list) and len(spec) > 1:
        if isinstance(spec[1], dict) and isinstance(spec[1].get("options"), list):
            return spec[1]["options"]
        if isinstance(spec[0], list):
            return spec[0]
    return None


def preflight_workflow(workflow: dict[str, Any], job: dict[str, Any],
                       object_info: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    checked_nodes = 0
    for node_id, node in workflow.items():
        if not isinstance(node, dict):
            errors.append(f"Node {node_id} is not an object")
            continue
        class_type = node.get("class_type")
        if not isinstance(class_type, str) or class_type not in object_info:
            errors.append(f"Node {node_id} requires unavailable ComfyUI node: {class_type}")
            continue
        checked_nodes += 1
        inputs = node.get("inputs") or {}
        schema = object_info[class_type].get("input", {})
        required = schema.get("required", {})
        optional = schema.get("optional", {})
        # Older ComfyUI exports serialize the SaveVideo codec widget as the
        # dotted key "format.codec". Current ComfyUI schemas expose it as a
        # top-level "codec" input (or may no longer expose it at all).
        # Translate the value when the live schema supports "codec"; otherwise
        # discard only the obsolete key. Never send an unknown dotted key to
        # the live API. An explicitly supplied modern "codec" wins.
        if class_type == "SaveVideo" and "format.codec" in inputs:
            legacy_codec = inputs.pop("format.codec")
            if "codec" in required or "codec" in optional:
                inputs.setdefault("codec", legacy_codec)
        missing = sorted(set(required) - set(inputs))
        if missing:
            errors.append(f"Node {node_id} ({class_type}) missing required inputs: {missing}")
        allowed = set(required) | set(optional)
        unknown = sorted(set(inputs) - allowed)
        if unknown:
            errors.append(f"Node {node_id} ({class_type}) has inputs absent from live schema: {unknown}")
    for requirement in job.get("model_requirements", []):
        class_type = requirement.get("node_class")
        field = requirement.get("input")
        selected = requirement.get("value")
        schema = object_info.get(class_type, {}).get("input", {})
        spec = schema.get("required", {}).get(field, schema.get("optional", {}).get(field))
        if spec is None:
            errors.append(f"Model selector {class_type}.{field} is unavailable")
            continue
        options = _combo_options(spec)
        if options is not None and selected not in options:
            errors.append(f"Required model is not installed/visible: {class_type}.{field}={selected}")
    return {
        "passed": not errors,
        "checked_node_count": checked_nodes,
        "required_node_classes": sorted({str(n.get("class_type")) for n in workflow.values()
                                         if isinstance(n, dict) and n.get("class_type")}),
        "errors": errors,
    }


def _upload_reference(server: str, path: Path, job_id: str) -> str:
    import requests
    suffix = path.suffix.lower()
    safe_name = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in job_id)
    filename = f"studio_{safe_name}{suffix}"
    with path.open("rb") as handle:
        response = requests.post(
            server.rstrip("/") + "/upload/image",
            files={"image": (filename, handle, "application/octet-stream")},
            data={"type": "input", "overwrite": "true"},
            timeout=120,
        )
    response.raise_for_status()
    payload = response.json()
    returned = payload.get("name")
    if not isinstance(returned, str) or not returned:
        raise RuntimeError(f"ComfyUI did not return an uploaded reference filename: {payload}")
    return returned


def _decode_video(path: Path, ffmpeg: str, timeout: float = 180) -> dict[str, Any]:
    executable = shutil.which(ffmpeg)
    if not executable:
        return {"passed": False, "error": f"FFmpeg executable not found: {ffmpeg}"}
    try:
        result = subprocess.run(
            [executable, "-v", "error", "-i", str(path), "-f", "null", "-"],
            capture_output=True, text=True, timeout=timeout, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"passed": False, "error": type(exc).__name__}
    return {"passed": result.returncode == 0,
            "error": result.stderr[-2000:] if result.returncode else ""}


def run_batch(batch_zip: str | Path, server: str = "http://127.0.0.1:8188",
              output_dir: str | Path = "build/kaggle-video-results",
              timeout_per_job: float = 1800, ffmpeg: str = "ffmpeg",
              ffprobe: str = "ffprobe") -> dict[str, Any]:
    import requests

    batch_path = Path(batch_zip).resolve()
    if not batch_path.is_file():
        raise FileNotFoundError(f"Batch ZIP not found: {batch_path}")
    destination = Path(output_dir).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="studio-video-batch-"))
    started = time.time()
    report: dict[str, Any] = {
        "report_type": "studio_kaggle_video_batch_execution",
        "schema_version": "1.0.0", "server": server,
        "preflight_passed": False, "inference_started": False,
        "jobs": [], "started_at_unix": started,
    }
    try:
        with zipfile.ZipFile(batch_path) as archive:
            _safe_extract(archive, work)
        manifest_path = work / "batch_manifest.json"
        if not manifest_path.is_file():
            raise ValueError("Batch archive is missing batch_manifest.json")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        jobs = manifest.get("jobs")
        if manifest.get("package_type") != "studio_kaggle_video_batch" or not isinstance(jobs, list) or not jobs:
            raise ValueError("Batch manifest type or jobs list is invalid")
        if manifest.get("job_count") != len(jobs):
            raise ValueError("Batch manifest job_count does not match its jobs list")

        health = requests.get(server.rstrip("/") + "/system_stats", timeout=20)
        health.raise_for_status()
        schema_response = requests.get(server.rstrip("/") + "/object_info", timeout=60)
        schema_response.raise_for_status()
        object_info = schema_response.json()
        if not isinstance(object_info, dict) or not object_info:
            raise RuntimeError("ComfyUI returned an empty or invalid /object_info schema")

        prepared: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any], Path | None]] = []
        for job in jobs:
            workflow_rel = PurePosixPath(str(job.get("workflow") or ""))
            if workflow_rel.is_absolute() or ".." in workflow_rel.parts:
                raise ValueError(f"Unsafe workflow path for job {job.get('job_id')}")
            workflow_path = work / Path(*workflow_rel.parts)
            if not workflow_path.is_file():
                raise FileNotFoundError(f"Workflow template missing for job {job.get('job_id')}")
            workflow_template = json.loads(workflow_path.read_text(encoding="utf-8"))
            workflow = workflow_template.get("workflow")
            if not isinstance(workflow, dict) or not workflow:
                raise ValueError(f"Workflow is empty for job {job.get('job_id')}")
            preflight = preflight_workflow(workflow, job, object_info)
            reference_path = None
            ref_rel = job.get("reference_archive_path")
            if ref_rel:
                safe_ref = PurePosixPath(str(ref_rel))
                if safe_ref.is_absolute() or ".." in safe_ref.parts:
                    raise ValueError(f"Unsafe reference path for job {job.get('job_id')}")
                reference_path = work / Path(*safe_ref.parts)
                if not reference_path.is_file():
                    raise FileNotFoundError(f"Reference image missing for job {job.get('job_id')}")
                if not job.get("reference_image_filename"):
                    raise ValueError(f"Reference image filename binding missing for job {job.get('job_id')}")
            if not preflight["passed"]:
                raise RuntimeError(f"ComfyUI preflight failed for {job.get('job_id')}: {preflight['errors']}")
            prepared.append((job, workflow_template, preflight, reference_path))

        report["preflight_passed"] = True
        report["preflight_jobs"] = [
            {"job_id": item[0].get("job_id"), **item[2]} for item in prepared
        ]
        report["inference_started"] = True
        for job, template, preflight, reference_path in prepared:
            job_id = str(job["job_id"])
            record: dict[str, Any] = {"job_id": job_id, "status": "running",
                                      "preflight": preflight}
            report["jobs"].append(record)
            try:
                reference_name = None
                if reference_path:
                    reference_name = _upload_reference(server, reference_path, job_id)
                request = VideoGenerationRequest(
                    job_id=job_id, project_id=str(job["project_id"]),
                    scene_id=str(job["scene_id"]), shot_id=str(job["shot_id"]),
                    prompt=str(job["prompt"]),
                    negative_prompt=str(job.get("negative_prompt") or ""),
                    duration_seconds=float(job.get("duration_seconds") or 5.0),
                    width=int(job.get("width") or 832), height=int(job.get("height") or 480),
                    fps=int(job.get("fps") or 24), seed=job.get("seed"),
                    reference_image_filename=reference_name,
                )
                progress: list[dict[str, Any]] = []
                adapter = ComfyUIWorkflowVideoAdapter(
                    template, server=server, timeout=timeout_per_job,
                    progress_callback=lambda item: progress.append(item),
                )
                result = adapter.generate(request)
                if result.status != "succeeded" or not result.output_uri:
                    raise RuntimeError(f"ComfyUI did not complete the job: {result.message}")
                response = requests.get(result.output_uri, stream=True, timeout=180)
                response.raise_for_status()
                suffix = Path(urlparse(result.output_uri).path).suffix or ".mp4"
                output_file = destination / f"{job_id}{suffix}"
                with output_file.open("wb") as handle:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            handle.write(chunk)
                if not output_file.is_file() or output_file.stat().st_size == 0:
                    raise RuntimeError("ComfyUI output download was empty")
                decode = _decode_video(output_file, ffmpeg)
                qc = inspect_video(output_file, ffprobe=ffprobe)
                record.update({
                    "status": "succeeded" if decode["passed"] and qc.get("status") in {"inspected", "review"} else "failed",
                    "output_file": str(output_file), "output_size_bytes": output_file.stat().st_size,
                    "decode": decode, "qc": qc, "progress_events": progress,
                    "message": "Video downloaded and decoded; technical QC report attached."
                               if decode["passed"] and qc.get("status") in {"inspected", "review"}
                               else "Output failed full decode or FFprobe inspection.",
                })
            except Exception as exc:
                record.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
        report["completed_at_unix"] = time.time()
        report["elapsed_seconds"] = round(report["completed_at_unix"] - started, 2)
        report["succeeded_count"] = sum(item["status"] == "succeeded" for item in report["jobs"])
        report["failed_count"] = sum(item["status"] == "failed" for item in report["jobs"])
        report_path = destination / "batch_execution_report.json"
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        with zipfile.ZipFile(destination / "studio_video_batch_results.zip", "w",
                             compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(report_path, "batch_execution_report.json")
            for item in report["jobs"]:
                output = item.get("output_file")
                if output and Path(output).is_file():
                    archive.write(output, f"videos/{Path(output).name}")
        return report
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run an approved Studio video batch on ComfyUI.")
    parser.add_argument("batch_zip", type=Path)
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--output-dir", type=Path, default=Path("build/kaggle-video-results"))
    parser.add_argument("--timeout-per-job", type=float, default=1800)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args()
    report = run_batch(args.batch_zip, args.server, args.output_dir,
                       args.timeout_per_job, args.ffmpeg, args.ffprobe)
    print(json.dumps({key: value for key, value in report.items()
                      if key not in {"jobs", "preflight_jobs"}}, indent=2))
    if report.get("failed_count", 0):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
