#!/usr/bin/env python3
"""Advisory technical QC for rendered video files.

This checks container/stream integrity and flags black or frozen intervals.
It deliberately does not claim to assess semantic correctness, identity,
cinematography, realism, or publishability; those require human review.
Requires ffprobe and ffmpeg on PATH.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any


def _run(command: list[str]) -> str:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise RuntimeError(
            f"Command failed ({result.returncode}): {' '.join(command)}\n"
            f"{result.stderr[-4000:]}"
        )
    return result.stdout + result.stderr


def inspect_video(path: str | Path, *, black_min_duration: float = 0.10,
                  freeze_min_duration: float = 0.50) -> dict[str, Any]:
    """Return a technical report; warnings are advisory, not an acceptance score."""
    source = Path(path).expanduser().resolve()
    if not source.is_file() or source.stat().st_size == 0:
        raise ValueError("video path must point to a non-empty file")
    if black_min_duration <= 0 or freeze_min_duration <= 0:
        raise ValueError("detection durations must be positive")

    raw = _run([
        "ffprobe", "-v", "error", "-count_frames", "-show_format",
        "-show_streams", "-of", "json", str(source),
    ])
    probe = json.loads(raw)
    streams = probe.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise ValueError("file contains no video stream")

    duration = float(probe.get("format", {}).get("duration") or video.get("duration") or 0)
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    frames = video.get("nb_read_frames") or video.get("nb_frames")
    frame_count = int(frames) if str(frames).isdigit() else None

    filters = (
        f"blackdetect=d={black_min_duration}:pix_th=0.10,"
        f"freezedetect=n=-50dB:d={freeze_min_duration}"
    )
    diagnostics = _run([
        "ffmpeg", "-hide_banner", "-i", str(source), "-vf", filters,
        "-an", "-f", "null", "-",
    ])
    black = [
        {"start": float(a), "end": float(b), "duration": float(d)}
        for a, b, d in re.findall(
            r"black_start:([0-9.]+)\s+black_end:([0-9.]+)\s+black_duration:([0-9.]+)",
            diagnostics,
        )
    ]
    freeze_starts = [float(x) for x in re.findall(r"freeze_start:([0-9.]+)", diagnostics)]
    freeze_ends = [float(x) for x in re.findall(r"freeze_end:([0-9.]+)", diagnostics)]
    freezes = [
        {"start": start, "end": end, "duration": round(end - start, 4)}
        for start, end in zip(freeze_starts, freeze_ends) if end >= start
    ]

    warnings: list[str] = []
    if duration <= 0:
        warnings.append("duration_missing_or_zero")
    if width < 640 or height < 360:
        warnings.append("low_resolution_for_general_delivery")
    if frame_count is None:
        warnings.append("frame_count_unavailable")
    if black:
        warnings.append("black_intervals_detected")
    if freezes:
        warnings.append("possible_frozen_intervals_detected")

    return {
        "schema_version": "1.0.0",
        "file": source.name,
        "file_bytes": source.stat().st_size,
        "technical_probe": {
            "container": probe.get("format", {}).get("format_name"),
            "duration_seconds": duration,
            "video_codec": video.get("codec_name"),
            "width": width,
            "height": height,
            "frame_rate": video.get("avg_frame_rate") or video.get("r_frame_rate"),
            "frame_count": frame_count,
            "pixel_format": video.get("pix_fmt"),
            "audio_streams": sum(1 for s in streams if s.get("codec_type") == "audio"),
        },
        "diagnostics": {"black_intervals": black, "possible_freeze_intervals": freezes},
        "warnings": warnings,
        "status": "technical_review_required" if warnings else "technical_checks_passed_review_required",
        "limitations": [
            "No semantic subject or character-identity assessment is performed.",
            "No visual realism, composition, motion aesthetics, or continuity score is inferred.",
            "Freeze and black-frame detections can flag intentional creative choices.",
            "A human must watch the complete clip and approve it before publication.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = inspect_video(args.video)
    except (ValueError, RuntimeError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    rendered = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
