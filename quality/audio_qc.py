"""Technical audio QC using local ffprobe and FFmpeg filters."""
from __future__ import annotations
import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


def inspect_audio(path: str | Path, ffprobe: str = "ffprobe", ffmpeg: str = "ffmpeg",
                  timeout: float = 45.0, min_duration: float = 0.1,
                  target_loudness_lufs: float = -16.0) -> dict[str, Any]:
    source = str(path)
    if not Path(source).is_file():
        return {"status": "not_inspected", "path": source,
                "issues": [{"code": "audio_file_missing", "severity": "error"}]}
    if not shutil.which(ffprobe):
        return {"status": "not_inspected", "path": source,
                "issues": [{"code": "ffprobe_unavailable", "severity": "warning"}]}
    probe = [ffprobe, "-v", "error", "-show_entries",
             "format=duration,format_name:stream=codec_type,codec_name,sample_rate,channels",
             "-of", "json", source]
    try:
        result = subprocess.run(probe, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "failed", "path": source,
                "issues": [{"code": "probe_execution_failed", "severity": "error",
                            "message": type(exc).__name__}]}
    if result.returncode:
        return {"status": "failed", "path": source,
                "issues": [{"code": "audio_probe_failed", "severity": "error",
                            "message": result.stderr[-1000:]}]}
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"status": "failed", "path": source,
                "issues": [{"code": "invalid_probe_json", "severity": "error"}]}
    stream = next((x for x in data.get("streams", []) if x.get("codec_type") == "audio"), None)
    fmt = data.get("format", {})
    try:
        duration = float(fmt.get("duration", 0))
    except (TypeError, ValueError):
        duration = 0.0
    issues = []
    if stream is None:
        issues.append({"code": "audio_stream_missing", "severity": "error"})
    if duration < min_duration:
        issues.append({"code": "duration_below_minimum", "severity": "error"})
    loudness = {"mean_volume_db": None, "max_volume_db": None}
    if stream is not None and shutil.which(ffmpeg):
        command = [ffmpeg, "-hide_banner", "-nostats", "-i", source,
                   "-af", "volumedetect", "-f", "null", "-"]
        try:
            measured = subprocess.run(command, capture_output=True, text=True,
                                      timeout=timeout, check=False)
            output = measured.stderr
            mean = re.search(r"mean_volume:\s*(-?inf|[-+]?\\d+(?:\\.\\d+)?) dB", output)
            peak = re.search(r"max_volume:\s*(-?inf|[-+]?\\d+(?:\\.\\d+)?) dB", output)
            if mean:
                loudness["mean_volume_db"] = None if mean.group(1) == "-inf" else float(mean.group(1))
            if peak:
                loudness["max_volume_db"] = None if peak.group(1) == "-inf" else float(peak.group(1))
            if measured.returncode:
                issues.append({"code": "volume_analysis_failed", "severity": "warning"})
            if loudness["max_volume_db"] is not None and loudness["max_volume_db"] >= -0.1:
                issues.append({"code": "possible_digital_clipping", "severity": "warning"})
            if loudness["mean_volume_db"] is None or loudness["mean_volume_db"] < -55:
                issues.append({"code": "very_low_or_silent_audio", "severity": "warning"})
        except (OSError, subprocess.TimeoutExpired) as exc:
            issues.append({"code": "volume_analysis_unavailable", "severity": "warning",
                           "message": type(exc).__name__})
    elif stream is not None:
        issues.append({"code": "ffmpeg_unavailable_for_level_analysis", "severity": "warning"})
    status = "failed" if any(x["severity"] == "error" for x in issues) else ("review" if issues else "inspected")
    return {"status": status, "path": source, "duration_seconds": duration,
            "codec": stream.get("codec_name") if stream else None,
            "sample_rate": int(stream.get("sample_rate", 0)) if stream else None,
            "channels": int(stream.get("channels", 0)) if stream else None,
            "measured_levels_db": loudness, "target_loudness_lufs": target_loudness_lufs,
            "issues": issues,
            "interpretation": "volumedetect peak/mean dB values are not LUFS measurements; target LUFS is advisory only."}


def build_audio_qc_report(manifest: dict[str, Any], base_dir: str | Path = ".",
                          ffprobe: str = "ffprobe", ffmpeg: str = "ffmpeg",
                          timeout: float = 45.0) -> dict[str, Any]:
    assets = manifest.get("assets")
    if not isinstance(assets, list):
        raise ValueError("audio manifest must contain an assets list")
    root = Path(base_dir)
    results = []
    for item in assets:
        if not isinstance(item, dict) or not item.get("asset_id") or not item.get("path"):
            raise ValueError("each audio asset needs asset_id and path")
        path = Path(item["path"])
        if not path.is_absolute():
            path = root / path
        result = inspect_audio(path, ffprobe, ffmpeg, timeout)
        result["asset_id"] = item["asset_id"]
        results.append(result)
    return {"schema_version": "1.0.0", "engine": "ffprobe_and_ffmpeg_audio_qc",
            "summary": {"asset_count": len(results),
                "inspected_count": sum(x["status"] in {"inspected", "review", "failed"} for x in results),
                "failed_count": sum(x["status"] == "failed" for x in results),
                "review_count": sum(x["status"] == "review" for x in results)},
            "assets": results,
            "limitations": ["Peak and mean dB are not integrated LUFS or true-peak measurements.",
                "No speech recognition, pronunciation, emotion, voice identity, lip-sync or subjective quality checks.",
                "Human listening review remains required."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect local dialogue, music and SFX audio files.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--timeout", type=float, default=45.0)
    parser.add_argument("--output", type=Path, default=Path("build/audio_qc_report.json"))
    args = parser.parse_args()
    report = build_audio_qc_report(json.loads(args.manifest.read_text(encoding="utf-8")),
                                   args.base_dir, args.ffprobe, args.ffmpeg, args.timeout)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Audio QC: {report['summary']['inspected_count']}/{report['summary']['asset_count']} inspected; "
          f"{report['summary']['failed_count']} failed, {report['summary']['review_count']} need review.")


if __name__ == "__main__":
    main()
