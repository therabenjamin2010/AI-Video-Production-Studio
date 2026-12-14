"""Technical inspection of generated video clips using the local ffprobe executable.

This validates container/stream metadata only. It does not judge motion, identity,
acting, visual continuity, audio quality, or cinematic merit.
"""
from __future__ import annotations
import argparse
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

def _optional_float(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _optional_int(value: Any) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def inspect_video(path: str | Path, ffprobe: str = "ffprobe", timeout: float = 30.0,
                  min_width: int = 640, min_height: int = 360,
                  min_duration: float = 0.5,
                  strict_resolution: bool = False) -> dict[str, Any]:
    source = str(path)
    if not shutil.which(ffprobe):
        return {"status": "not_inspected", "path": source,
                "issues": [{"code": "ffprobe_unavailable", "severity": "warning"}]}
    command = [ffprobe, "-v", "error", "-show_entries",
               "format=duration,format_name:stream=codec_type,codec_name,width,height,avg_frame_rate",
               "-of", "json", source]
    try:
        completed = subprocess.run(command, capture_output=True, text=True,
                                   timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "failed", "path": source,
                "issues": [{"code": "probe_execution_failed", "severity": "error",
                            "message": type(exc).__name__}]}
    if completed.returncode != 0:
        return {"status": "failed", "path": source,
                "issues": [{"code": "video_probe_failed", "severity": "error",
                            "message": completed.stderr[-1000:]}]}
    try:
        data = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return {"status": "failed", "path": source,
                "issues": [{"code": "invalid_probe_json", "severity": "error"}]}
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    issues = []
    if not video:
        issues.append({"code": "video_stream_missing", "severity": "error"})
    fmt = data.get("format", {})
    try:
        duration = float(fmt.get("duration", 0))
    except (TypeError, ValueError):
        duration = 0.0
    if duration < min_duration:
        issues.append({"code": "duration_below_minimum", "severity": "error"})
    if video:
        width, height = int(video.get("width", 0)), int(video.get("height", 0))
        if width < min_width or height < min_height:
            issues.append({"code": "resolution_below_minimum",
                           "severity": "error" if strict_resolution else "warning",
                           "message": f"Video is {width}x{height}; required minimum is {min_width}x{min_height}."})
        frame_rate = video.get("avg_frame_rate", "0/0")
    else:
        width = height = 0
        frame_rate = "0/0"
    return {"status": "failed" if any(x["severity"] == "error" for x in issues)
            else ("review" if issues else "inspected"),
            "path": source, "duration_seconds": duration, "width": width, "height": height,
            "frame_rate": frame_rate, "video_codec": video.get("codec_name") if video else None,
            "audio_stream_present": audio is not None,
            "audio_stream": ({"codec": audio.get("codec_name"),
                "duration_seconds": _optional_float(audio.get("duration")),
                "sample_rate": _optional_int(audio.get("sample_rate")),
                "channels": _optional_int(audio.get("channels"))} if audio else None),
            "format": fmt.get("format_name"), "issues": issues}

def build_video_qc_report(manifest: dict[str, Any], ffprobe: str = "ffprobe",
                          base_dir: str | Path = ".", timeout: float = 30.0,
                          min_width: int = 640, min_height: int = 360,
                          min_duration: float = 0.5,
                          strict_resolution: bool = False) -> dict[str, Any]:
    results = manifest.get("results")
    if not isinstance(results, list):
        raise ValueError("video manifest must contain a results list")
    root = Path(base_dir)
    assets = []
    for item in results:
        if not isinstance(item, dict):
            raise ValueError("each video result must be an object")
        asset_id = item.get("asset_id") or item.get("job_id")
        if not asset_id:
            raise ValueError("each video result needs asset_id or job_id")
        if item.get("status") == "simulated":
            record = {"asset_id": asset_id, "status": "not_inspected",
                      "issues": [{"code": "simulated_output", "severity": "warning"}]}
        elif item.get("status") not in {"success", "succeeded"} or not item.get("output_uri"):
            record = {"asset_id": asset_id, "status": "not_inspected",
                      "issues": [{"code": "generation_not_successful", "severity": "error"}]}
        else:
            uri = str(item["output_uri"])
            path = Path(uri)
            if not path.is_absolute() and not uri.startswith(("http://", "https://")):
                path = root / path
            record = inspect_video(str(path) if uri.startswith(("http://", "https://")) else path,
                                   ffprobe, timeout, min_width, min_height, min_duration,
                                   strict_resolution)
            record["asset_id"] = asset_id
        assets.append(record)
    return {"schema_version": "1.0.0", "project_id": manifest.get("project_id"),
            "engine": "ffprobe_video_stream_integrity", "semantic_video_analysis_performed": False,
            "quality_profile": "strict_resolution" if strict_resolution else "baseline_review",
            "summary": {"asset_count": len(assets),
                        "inspected_count": sum(x["status"] in {"inspected","review","failed"} for x in assets),
                        "error_count": sum(i["severity"]=="error" for x in assets for i in x.get("issues",[])),
                        "warning_count": sum(i["severity"]=="warning" for x in assets for i in x.get("issues",[]))},
            "assets": assets,
            "limitations": ["Metadata and stream integrity only; no sampled-frame visual inspection.",
                            "No character identity, wardrobe, motion, continuity, lip-sync or audio-quality analysis.",
                            "Remote media is probed directly only when ffprobe can access its URL."]}

def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect generated video stream metadata with ffprobe.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--min-width", type=int, default=640)
    parser.add_argument("--min-height", type=int, default=360)
    parser.add_argument("--min-duration", type=float, default=0.5)
    parser.add_argument("--strict-resolution", action="store_true",
                        help="Reject clips below the configured minimum resolution instead of flagging them for review.")
    parser.add_argument("--output", type=Path, default=Path("build/video_qc_report.json"))
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    report = build_video_qc_report(manifest, args.ffprobe, args.base_dir, args.timeout,
                                   args.min_width, args.min_height, args.min_duration,
                                   args.strict_resolution)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Inspected {report['summary']['inspected_count']}/{report['summary']['asset_count']} clips; "
          f"{report['summary']['error_count']} errors, {report['summary']['warning_count']} warnings.")

if __name__ == "__main__":
    main()
