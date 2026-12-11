"""Post-render technical and metadata-driven continuity audit for scene assemblies."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from quality.video_qc import inspect_video
from quality.audio_qc import inspect_audio
from quality.subtitle_qc import inspect_srt
from quality.film_continuity import audit_film_continuity


def _fps(value: Any) -> float | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        if "/" in value:
            numerator, denominator = value.split("/", 1)
            return float(numerator) / float(denominator)
        return float(value)
    except (ValueError, ZeroDivisionError):
        return None


def audit_assembled_film(root: str | Path, project_id: str, plan: dict[str, Any],
                         output_file: str | Path, ffprobe: str = "ffprobe",
                         ffmpeg: str = "ffmpeg",
                         continuity_observations_file: str | None = None,
                         report_file: str | Path | None = None) -> dict[str, Any]:
    root = Path(root).resolve()
    output = Path(output_file).resolve()
    if not output.is_relative_to(root) or not output.is_file():
        raise ValueError("assembled film must exist inside the project root")
    video = inspect_video(output, ffprobe, min_width=1, min_height=1,
                          min_duration=max(0.1, float(plan.get("duration_seconds", 0)) * 0.95))
    expected = plan["canvas"]
    issues: list[dict[str, Any]] = []
    if video.get("status") in {"failed", "not_inspected"}:
        issues.extend(video.get("issues", []))
    if video.get("width") != expected["width"] or video.get("height") != expected["height"]:
        issues.append({"code": "assembled_canvas_mismatch", "severity": "error",
                       "expected": [expected["width"], expected["height"]],
                       "actual": [video.get("width"), video.get("height")]})
    actual_fps = _fps(video.get("frame_rate"))
    if actual_fps is None or abs(actual_fps - float(expected["fps"])) > 0.05:
        issues.append({"code": "assembled_frame_rate_mismatch", "severity": "error",
                       "expected": expected["fps"], "actual": video.get("frame_rate")})
    actual_duration = float(video.get("duration_seconds") or 0)
    target_duration = float(plan.get("duration_seconds") or 0)
    if abs(actual_duration - target_duration) > max(0.15, target_duration * 0.02):
        issues.append({"code": "assembled_duration_mismatch", "severity": "warning",
                       "expected_seconds": target_duration, "actual_seconds": actual_duration})
    audio = None
    audio_path = plan.get("audio_file")
    embedded_audio = video.get("audio_stream") or {}
    embedded_audio_duration = embedded_audio.get("duration_seconds")
    if embedded_audio_duration is not None and target_duration > 0:
        if abs(float(embedded_audio_duration) - target_duration) > max(0.15, target_duration * 0.02):
            issues.append({"code": "embedded_audio_duration_mismatch", "severity": "warning",
                           "expected_seconds": target_duration,
                           "actual_seconds": float(embedded_audio_duration)})
    if audio_path:
        candidate = (root / audio_path).resolve()
        if not candidate.is_relative_to(root):
            raise ValueError("audio path escapes project root")
        audio = inspect_audio(candidate, ffprobe, ffmpeg)
        if audio.get("status") in {"failed", "not_inspected", "review"}:
            issues.extend({"code": "audio_" + x.get("code", "qc_issue"),
                           "severity": x.get("severity", "warning")} for x in audio.get("issues", []))
        if not video.get("audio_stream_present"):
            issues.append({"code": "assembled_audio_stream_missing", "severity": "error"})
        audio_duration = audio.get("duration_seconds")
        if audio_duration is not None and target_duration > 0:
            try:
                audio_duration = float(audio_duration)
            except (TypeError, ValueError):
                audio_duration = None
            if audio_duration is not None and abs(audio_duration - target_duration) > max(0.15, target_duration * 0.02):
                issues.append({"code": "assembled_audio_duration_mismatch", "severity": "warning",
                               "expected_seconds": target_duration, "actual_seconds": audio_duration})
    subtitles = None
    subtitle_path = plan.get("subtitle_file")
    if subtitle_path:
        candidate = (root / subtitle_path).resolve()
        if not candidate.is_relative_to(root):
            raise ValueError("subtitle path escapes project root")
        subtitles = inspect_srt(candidate)
        if subtitles.get("status") in {"failed", "review"}:
            issues.extend({"code": "subtitle_" + x.get("code", "qc_issue"),
                           "severity": x.get("severity", "error" if subtitles.get("status") == "failed" else "warning")}
                          for x in subtitles.get("issues", []))
    continuity = None
    if continuity_observations_file:
        observation_path = (root / continuity_observations_file).resolve()
        if not observation_path.is_relative_to(root) or not observation_path.is_file():
            raise ValueError("continuity observations file must exist inside the project root")
        continuity = audit_film_continuity(json.loads(observation_path.read_text(encoding="utf-8")))
        if continuity["summary"]["review_count"]:
            issues.append({"code": "visual_continuity_requires_review", "severity": "warning",
                           "review_shots": continuity["summary"]["review_count"]})
    else:
        issues.append({"code": "visual_continuity_not_observed", "severity": "warning",
                       "message": "No human-reviewed or detector-produced entity observations were supplied."})
    error_count = sum(x.get("severity") == "error" for x in issues)
    warning_count = sum(x.get("severity") == "warning" for x in issues)
    report = {
        "schema_version": "1.0.0", "project_id": project_id,
        "engine": "post_render_assembly_quality_audit",
        "status": "failed" if error_count else ("review_required" if warning_count else "passed"),
        "rendered_film": str(output.relative_to(root)),
        "video": video, "audio": audio, "subtitles": subtitles,
        "continuity": continuity,
        "summary": {"error_count": error_count, "warning_count": warning_count,
                    "shot_count": len(plan.get("segments", [])),
                    "still_placeholder_count": plan.get("summary", {}).get("still_placeholders", 0)},
        "issues": issues,
        "limitations": [
            "Video checks inspect container and stream metadata, not visual quality or motion.",
            "Audio checks inspect stream metadata and basic peak/mean levels, not LUFS, intelligibility, voice identity or lip-sync.",
            "Subtitle checks validate SRT structure, not speech accuracy or synchronization.",
            "Visual continuity is compared only when explicit entity observations are supplied; pixels are not automatically understood by this audit.",
            "Human creative review remains required before release."
        ]
    }
    report_path = (root / report_file).resolve() if report_file else root / "build" / "scene-to-shot" / project_id / "assembly-quality-report.json"
    if not report_path.is_relative_to(root):
        raise ValueError("quality report path escapes project root")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    temp = report_path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(report_path)
    report["report_file"] = str(report_path.relative_to(root))
    return report
