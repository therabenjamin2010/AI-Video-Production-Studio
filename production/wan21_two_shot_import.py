"""Import report-verified Wan 2.1 multi-shot evidence into the Studio.

The importer registers each independently generated shot as a normal video job.
It does not claim semantic continuity or human approval.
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


def _safe_archive(archive: zipfile.ZipFile) -> None:
    for entry in archive.infolist():
        name = PurePosixPath(entry.filename)
        mode = entry.external_attr >> 16
        if name.is_absolute() or ".." in name.parts or "\\" in entry.filename:
            raise ValueError("Wan 2.1 bundle contains an unsafe archive path")
        if entry.flag_bits & 0x1:
            raise ValueError("Wan 2.1 bundle may not contain encrypted entries")
        if mode and (mode & 0o170000) == 0o120000:
            raise ValueError("Wan 2.1 bundle may not contain symbolic links")


def import_wan21_two_shot_result(root: str | Path, bundle_file: str, report_file: str,
                                  project_id: str, scene_id: str) -> dict[str, Any]:
    """Verify and localize two distinct Wan 2.1 shots into a standard video manifest."""
    project = Path(root).resolve()
    for label, value in (("project_id", project_id), ("scene_id", scene_id)):
        if not isinstance(value, str) or not _SAFE_ID.fullmatch(value):
            raise ValueError(f"{label} must use 1-64 safe letters, numbers, underscores or hyphens")
    bundle = _inside(project, bundle_file, "Wan 2.1 bundle")
    report_path = _inside(project, report_file, "Wan 2.1 report")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if not isinstance(report, dict) or report.get("video_generation_status") != "passed":
        raise ValueError("Wan 2.1 report does not confirm completed video inference")
    if report.get("live_schema_validation") is not True or report.get("model_download_performed") is not True:
        raise ValueError("Wan 2.1 report is missing live model and workflow validation evidence")
    if report.get("two_shot_master", {}).get("source_hashes_distinct") is not True:
        raise ValueError("Wan 2.1 report does not confirm distinct source shots")
    if report.get("two_shot_master", {}).get("source_looping") is not False:
        raise ValueError("Wan 2.1 report does not confirm non-looped assembly")
    visual = report.get("visual_review", {})
    if visual.get("human_visual_review_required") is not True:
        raise ValueError("Wan 2.1 report must preserve the human visual-review gate")

    shots = report.get("shot_generation_results")
    if not isinstance(shots, list) or len(shots) != 2:
        raise ValueError("Wan 2.1 report must contain exactly two independently generated shots")
    seen_ids: set[str] = set()
    seen_hashes: set[str] = set()
    validated: list[dict[str, Any]] = []
    for shot in shots:
        if not isinstance(shot, dict) or shot.get("generation_status") != "passed":
            raise ValueError("Every Wan 2.1 shot must have passed technical generation checks")
        shot_id = shot.get("shot_id")
        filename = shot.get("file")
        digest = shot.get("sha256")
        size = shot.get("bytes")
        if not isinstance(shot_id, str) or not _SAFE_ID.fullmatch(shot_id) or shot_id in seen_ids:
            raise ValueError("Wan 2.1 shot IDs must be unique safe identifiers")
        if not isinstance(filename, str) or PurePosixPath(filename).name != filename or Path(filename).suffix.lower() != ".mp4":
            raise ValueError("Wan 2.1 shot filename must be a simple MP4 filename")
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise ValueError("Wan 2.1 shot report contains an invalid SHA-256 digest")
        if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= _MAX_VIDEO_BYTES:
            raise ValueError("Wan 2.1 shot report contains an invalid video size")
        width, height = shot.get("width"), shot.get("height")
        frames = shot.get("frames_decoded")
        for label, value, maximum in (("width", width, 16384), ("height", height, 16384), ("frames", frames, 1000000)):
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
                raise ValueError(f"Wan 2.1 shot report contains an invalid {label}")
        seen_ids.add(shot_id)
        seen_hashes.add(digest.lower())
        validated.append({**shot, "shot_id": shot_id, "file": filename, "sha256": digest.lower()})
    if len(seen_hashes) != 2:
        raise ValueError("Wan 2.1 source shots must have distinct SHA-256 hashes")

    requests: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    with zipfile.ZipFile(bundle, "r") as archive:
        _safe_archive(archive)
        names = [entry.filename for entry in archive.infolist()]
        for shot in validated:
            if names.count(shot["file"]) != 1:
                raise ValueError(f"Wan 2.1 bundle must contain exactly one {shot['file']}")
            entry = archive.getinfo(shot["file"])
            if entry.file_size != shot["bytes"] or entry.file_size > _MAX_VIDEO_BYTES:
                raise ValueError(f"Wan 2.1 bundle size does not match report for {shot['shot_id']}")
            destination = project / "build" / "scene-to-shot" / project_id / "wan21" / f"{shot['shot_id']}.mp4"
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                raise FileExistsError(f"Refusing to overwrite an existing Wan 2.1 shot: {destination}")
            temporary = destination.with_suffix(".mp4.tmp")
            digest = hashlib.sha256()
            total = 0
            try:
                with archive.open(entry, "r") as source, temporary.open("xb") as target:
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > _MAX_VIDEO_BYTES:
                            raise ValueError("Wan 2.1 shot exceeds the 1 GiB import limit")
                        digest.update(chunk)
                        target.write(chunk)
                if total != shot["bytes"] or digest.hexdigest().lower() != shot["sha256"]:
                    raise ValueError(f"Wan 2.1 video checksum or byte count mismatch for {shot['shot_id']}")
                with temporary.open("rb") as stream:
                    header = stream.read(12)
                if len(header) < 8 or header[4:8] != b"ftyp":
                    raise ValueError(f"Wan 2.1 imported file is not a valid MP4 container: {shot['shot_id']}")
                os.link(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)

            relative = destination.relative_to(project).as_posix()
            job_id = f"wan21-{shot['shot_id']}"
            requests.append({
                "job_id": job_id, "project_id": project_id, "scene_id": scene_id,
                "shot_id": shot["shot_id"], "prompt": "Imported from report-verified Wan 2.1 T4 generation",
                "width": shot["width"], "height": shot["height"], "fps": 16,
                "duration_seconds": round(shot["frames_decoded"] / 16, 3),
                "seed": shot.get("seed"), "reference_image_filename": None,
            })
            results.append({
                "job_id": job_id, "status": "succeeded", "output_uri": relative,
                "local_path": relative, "model_name": "Wan 2.1 T2V 1.3B FP16",
                "message": "Imported from a report-verified Kaggle Wan 2.1 run.",
                "bytes": shot["bytes"], "sha256": shot["sha256"],
            })

    manifest = {
        "schema_version": "1.0.0", "manifest_type": "shot_video_generation",
        "project_id": project_id, "backend": "kaggle-wan21-t4",
        "execution_mode": "remote_kaggle_inference", "request_count": 2, "result_count": 2,
        "succeeded_count": 2, "failed_count": 0, "requests": requests, "results": results,
        "notes": [
            "Source MP4 sizes and SHA-256 hashes were verified during import.",
            "The shots were independently generated with text-to-video; same-subject identity is not guaranteed.",
            "Technical video QC and human visual review are required before assembly.",
        ],
    }
    manifest_path = project / "build" / "scene-to-shot" / project_id / "video_manifest_wan21.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    if manifest_path.exists():
        raise FileExistsError(f"Refusing to overwrite an existing Wan 2.1 manifest: {manifest_path}")
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "status": "imported_for_review", "manifest": manifest,
        "video_files": [item["local_path"] for item in results],
        "manifest_file": manifest_path.relative_to(project).as_posix(),
        "message": "Both Wan 2.1 shots were verified and registered. Run video QC and human visual review before assembly.",
    }
