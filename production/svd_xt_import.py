"""Import a verified Kaggle SVD XT pilot clip into the Studio video pipeline.

The importer accepts only a successful pilot report and its matching ZIP bundle.
It never marks an unverified or simulated output as a completed video.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_SHA256 = re.compile(r"^[a-fA-F0-9]{64}$")
_MAX_VIDEO_BYTES = 1024 * 1024 * 1024


def _inside(root: Path, value: str, label: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute() or not value.strip() or ".." in candidate.parts:
        raise ValueError(f"{label} must be a safe project-relative path")
    resolved = (root / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"{label} escapes the Studio directory")
    if not resolved.is_file():
        raise FileNotFoundError(f"{label} does not exist: {value}")
    return resolved


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def import_svd_xt_result(root: str | Path, bundle_file: str, report_file: str,
                         project_id: str, scene_id: str, shot_id: str) -> dict[str, Any]:
    """Verify, localize and register one SVD XT clip as a normal video manifest."""
    project = Path(root).resolve()
    for label, value in (("project_id", project_id), ("scene_id", scene_id), ("shot_id", shot_id)):
        if not isinstance(value, str) or not _SAFE_ID.fullmatch(value):
            raise ValueError(f"{label} must use 1-64 safe letters, numbers, underscores or hyphens")

    bundle = _inside(project, bundle_file, "SVD XT bundle")
    report_path = _inside(project, report_file, "SVD XT report")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if not isinstance(report, dict) or report.get("status") != "inference_completed_visual_review_required":
        raise ValueError("SVD XT report does not confirm completed video inference")
    if report.get("model_id") != "stabilityai/stable-video-diffusion-img2vid-xt-1-1":
        raise ValueError("SVD XT report model_id does not match the supported model")
    video_meta = report.get("video")
    if not isinstance(video_meta, dict) or not isinstance(video_meta.get("sha256"), str):
        raise ValueError("SVD XT report is missing video integrity metadata")
    if not _SHA256.fullmatch(video_meta["sha256"]):
        raise ValueError("SVD XT report contains an invalid SHA-256 digest")
    expected_size = video_meta.get("bytes")
    if isinstance(expected_size, bool) or not isinstance(expected_size, int) or not 1 <= expected_size <= _MAX_VIDEO_BYTES:
        raise ValueError("SVD XT report contains an invalid video size")

    frames = video_meta.get("frames", 25)
    fps = video_meta.get("fps", 7)
    width = video_meta.get("width", 1024)
    height = video_meta.get("height", 576)
    if isinstance(frames, bool) or not isinstance(frames, int) or not 1 <= frames <= 10000:
        raise ValueError("SVD XT report contains an invalid frame count")
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not math.isfinite(fps) or not 0 < fps <= 240:
        raise ValueError("SVD XT report contains an invalid frame rate")
    for label, dimension in (("width", width), ("height", height)):
        if isinstance(dimension, bool) or not isinstance(dimension, int) or not 1 <= dimension <= 16384:
            raise ValueError(f"SVD XT report contains an invalid {label}")

    member_name = "svd_xt_reference_25frames.mp4"
    with zipfile.ZipFile(bundle, "r") as archive:
        entries = archive.infolist()
        for entry in entries:
            name = PurePosixPath(entry.filename)
            mode = entry.external_attr >> 16
            if name.is_absolute() or ".." in name.parts or "\\\\" in entry.filename:
                raise ValueError("SVD XT bundle contains an unsafe archive path")
            if entry.flag_bits & 0x1:
                raise ValueError("SVD XT bundle may not contain encrypted entries")
            if mode and (mode & 0o170000) == 0o120000:
                raise ValueError("SVD XT bundle may not contain symbolic links")
        matches = [entry for entry in entries if entry.filename == member_name]
        if len(matches) != 1:
            raise ValueError(f"SVD XT bundle must contain exactly one {member_name}")
        entry = matches[0]
        if entry.file_size != expected_size or entry.file_size > _MAX_VIDEO_BYTES:
            raise ValueError("SVD XT bundle video size does not match the report")

        destination = project / "build" / "scene-to-shot" / project_id / "svd-xt" / f"{shot_id}.mp4"
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            raise FileExistsError(f"Refusing to overwrite an existing SVD XT shot: {destination}")
        temporary = destination.with_suffix(".mp4.tmp")
        digest = hashlib.sha256()
        total = 0
        try:
            # Exclusive creation prevents a stale file or symlink from being followed.
            with archive.open(entry, "r") as source, temporary.open("xb") as target:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > _MAX_VIDEO_BYTES:
                        raise ValueError("SVD XT video exceeds the 1 GiB import limit")
                    digest.update(chunk)
                    target.write(chunk)
            if total != expected_size or digest.hexdigest().lower() != video_meta["sha256"].lower():
                raise ValueError("SVD XT video SHA-256 or byte count does not match its report")
            # MP4 files begin with an ISO base media file-type box.
            with temporary.open("rb") as stream:
                header = stream.read(12)
            if len(header) < 8 or header[4:8] != b"ftyp":
                raise ValueError("Imported file does not have an MP4 ftyp header")
            # Hard-link creation is atomic and fails rather than replacing a file
            # that appeared at the destination after the initial existence check.
            os.link(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)

    relative_video = destination.relative_to(project).as_posix()
    request = {
        "job_id": f"svdxt-{shot_id}", "project_id": project_id, "scene_id": scene_id,
        "shot_id": shot_id, "prompt": "Imported SVD XT reference-conditioned generation",
        "width": width, "height": height, "fps": fps, "duration_seconds": round(frames / float(fps), 3),
        "seed": None, "reference_image_filename": None,
    }
    result = {
        "job_id": request["job_id"], "status": "succeeded",
        "output_uri": relative_video, "local_path": relative_video,
        "model_name": report["model_id"], "message": "Imported from a report-verified Kaggle SVD XT run.",
        "bytes": expected_size, "sha256": video_meta["sha256"].lower(),
    }
    manifest = {
        "schema_version": "1.0.0", "manifest_type": "shot_video_generation",
        "project_id": project_id, "backend": "kaggle-svd-xt",
        "execution_mode": "remote_kaggle_inference", "request_count": 1, "result_count": 1,
        "succeeded_count": 1, "failed_count": 0, "requests": [request], "results": [result],
        "notes": ["The source report and video checksum were verified during import.",
                  "Technical video QC and human visual review are still required before assembly."],
    }
    manifest_path = project / "build" / "scene-to-shot" / project_id / "video_manifest_svd_xt.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    return {"status": "imported_for_review", "manifest": manifest,
            "video_file": relative_video,
            "manifest_file": manifest_path.relative_to(project).as_posix(),
            "sha256": video_meta["sha256"].lower(),
            "message": "SVD XT video imported and registered. Run video QC and human visual review before assembly."}
