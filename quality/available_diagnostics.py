"""Run only locally available, dependency-light diagnostics for a studio project.

No model weights are downloaded. Optional motion analysis runs only when its
manifest and OpenCV dependency are already available. Every skipped check is
reported explicitly; this module never generates or regenerates media.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

from quality.visual_qc import build_visual_qc_report
from quality.video_qc import build_video_qc_report


def _read(root: Path, relative: str) -> tuple[dict[str, Any] | None, Path | None]:
    # Production workflows place their manifests inside the configured output
    # directory (normally ./build); root-level fallback supports standalone use.
    candidates = (root / "build" / relative, root / relative)
    for path in candidates:
        if path.is_file():
            value = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                raise ValueError(f"{path.relative_to(root)} must contain a JSON object")
            return value, path
    return None, None


def _write(root: Path, relative: str, report: dict[str, Any]) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run_available_diagnostics(root: Path) -> dict[str, Any]:
    """Run available technical image/video checks and optional configured motion QC."""
    root = root.resolve()
    checks: list[dict[str, Any]] = []

    image_manifest, image_path = _read(root, "keyframe_manifest.json")
    if image_manifest is None:
        image_manifest, image_path = _read(root, "shot_reference_map.json")
    if image_manifest is not None and isinstance(image_manifest.get("results"), list):
        report = build_visual_qc_report(image_manifest, root)
        _write(root, "build/shot_visual_qc_report.json", report)
        checks.append({"id": "technical_image_qc", "status": "completed",
                       "output": "build/shot_visual_qc_report.json",
                       "manifest": str(image_path.relative_to(root)),
                       "summary": report["summary"],
                       "inference_performed": False})
    else:
        checks.append({"id": "technical_image_qc", "status": "skipped",
                       "reason": "No supported keyframe generation manifest with a results list was found."})

    video_manifest, video_path = _read(root, "video_manifest_local.json")
    if video_manifest is not None and isinstance(video_manifest.get("results"), list):
        report = build_video_qc_report(video_manifest, base_dir=root)
        _write(root, "build/video_qc_report.json", report)
        unavailable = any(
            issue.get("code") == "ffprobe_unavailable"
            for asset in report.get("assets", []) for issue in asset.get("issues", [])
        )
        checks.append({"id": "technical_video_qc",
                       "status": "completed_with_skips" if unavailable else "completed",
                       "output": "build/video_qc_report.json",
                       "manifest": str(video_path.relative_to(root)),
                       "summary": report["summary"], "inference_performed": False,
                       **({"reason": "ffprobe is not installed; affected clips were marked not_inspected."}
                          if unavailable else {})})
    else:
        checks.append({"id": "technical_video_qc", "status": "skipped",
                       "reason": "No localized video manifest with a results list was found."})

    temporal_manifest, temporal_path = _read(root, "video_analysis_manifest.json")
    if temporal_manifest is not None and isinstance(temporal_manifest.get("clips"), list):
        if importlib.util.find_spec("cv2") is None:
            checks.append({"id": "temporal_motion_qc", "status": "skipped",
                           "reason": "OpenCV is not installed; no frames were analyzed."})
        else:
            from quality.temporal_consistency import OpenCVMotionAnalyzer, analyze_manifest
            report = analyze_manifest(temporal_manifest, OpenCVMotionAnalyzer(), base_dir=root)
            _write(root, "build/temporal_consistency_report.json", report)
            checks.append({"id": "temporal_motion_qc", "status": "completed",
                           "output": "build/temporal_consistency_report.json",
                           "manifest": str(temporal_path.relative_to(root)),
                           "summary": report["summary"], "inference_performed": True,
                           "model": "OpenCV frame difference and optical flow"})
    else:
        checks.append({"id": "temporal_motion_qc", "status": "skipped",
                       "reason": "No prepared video_analysis_manifest.json was found."})

    return {"checks": checks,
            "completed_count": sum(x["status"].startswith("completed") for x in checks),
            "skipped_count": sum(x["status"] == "skipped" for x in checks),
            "media_generation_performed": False,
            "automatic_regeneration_performed": False,
            "message": "Available local diagnostics finished. Skipped checks are listed with their reasons."}
