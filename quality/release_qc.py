"""Run role-aware technical QC over a delivery manifest."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any

from production.exports import inspect_export
from quality.video_qc import inspect_video
from quality.audio_qc import inspect_audio
from quality.subtitle_qc import inspect_srt

EXPORT_ROLE_PROFILE = {
    "landscape_export": "landscape_1080p",
    "vertical_export": "vertical_1080p",
    "square_export": "square_1080p",
}
VIDEO_ROLES = {"film_master", *EXPORT_ROLE_PROFILE.keys()}


def build_release_qc_report(delivery: dict[str, Any], base_dir: str | Path = ".",
                            ffprobe: str = "ffprobe", ffmpeg: str = "ffmpeg") -> dict[str, Any]:
    assets = delivery.get("assets")
    if not isinstance(assets, list):
        raise ValueError("delivery manifest must contain an assets list")
    root = Path(base_dir).resolve()
    results = []
    for asset in assets:
        if not isinstance(asset, dict):
            raise ValueError("each delivery asset must be an object")
        role = asset.get("role", "unspecified")
        raw_path = asset.get("path")
        if not raw_path:
            raise ValueError("each delivery asset needs a path")
        supplied = Path(raw_path)
        path = (supplied if supplied.is_absolute() else root / supplied).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            results.append({"asset_id": asset.get("asset_id"), "role": role, "status": "failed",
                            "issues": [{"code": "asset_path_outside_project", "severity": "error"}]})
            continue
        if not path.is_file():
            results.append({"asset_id": asset.get("asset_id"), "role": role, "status": "failed",
                            "path": str(path),
                            "issues": [{"code": "asset_file_missing", "severity": "error"}]})
            continue
        try:
            if role in EXPORT_ROLE_PROFILE:
                check = inspect_export(path, EXPORT_ROLE_PROFILE[role], ffprobe)
                result = {"status": "inspected", "path": str(path), "verification": check, "issues": []}
            elif role == "film_master":
                check = inspect_video(path, ffprobe)
                result = {**check}
            elif role == "final_audio_mix":
                check = inspect_audio(path, ffprobe, ffmpeg)
                result = {**check}
            elif role == "subtitle_file":
                check = inspect_srt(path)
                result = {**check}
            else:
                result = {"status": "not_applicable", "path": str(path), "issues": []}
        except (OSError, RuntimeError, ValueError) as exc:
            result = {"status": "failed", "path": str(path),
                      "issues": [{"code": "technical_qc_execution_failed", "severity": "error",
                                  "message": str(exc)[:500]}]}
        result.update({"asset_id": asset.get("asset_id"), "role": role})
        results.append(result)
    errors = sum(issue.get("severity") == "error" for item in results for issue in item.get("issues", []))
    warnings = sum(issue.get("severity") == "warning" for item in results for issue in item.get("issues", []))
    failed = sum(item.get("status") == "failed" for item in results)
    return {"schema_version": "1.0.0", "engine": "role_aware_release_media_qc",
            "project": delivery.get("project", {}),
            "summary": {"asset_count": len(results),
                        "inspected_count": sum(item.get("status") in {"inspected", "review"} for item in results),
                        "failed_count": failed, "error_count": errors, "warning_count": warnings},
            "assets": results,
            "release_qc_status": "failed" if failed or errors else ("review" if warnings else "passed"),
            "limitations": ["Video QC checks stream metadata; only derivative exports receive exact profile dimension and frame-rate checks.",
                "Audio QC checks stream metadata and basic peak/mean levels, not integrated LUFS, true peak, speech intelligibility or subjective mix quality.",
                "Subtitle QC checks SRT structure only; it does not compare captions with spoken dialogue or verify synchronization.",
                "Human review remains required for creative quality, framing, lip-sync and final release approval."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run technical QC on assets in a delivery manifest.")
    parser.add_argument("delivery_manifest", type=Path)
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--output", type=Path, default=Path("build/qc_report.json"))
    args = parser.parse_args()
    delivery = json.loads(args.delivery_manifest.read_text(encoding="utf-8"))
    report = build_release_qc_report(delivery, args.base_dir, args.ffprobe, args.ffmpeg)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Release QC: {report['summary']['inspected_count']}/{report['summary']['asset_count']} inspected; "
          f"{report['summary']['failed_count']} failed, {report['summary']['warning_count']} warnings.")
    if report["release_qc_status"] == "failed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
