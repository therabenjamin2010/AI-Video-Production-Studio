"""Assemble generated shot clips, dialogue mix and subtitles into a film master."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any


def _shot_slug(value: str) -> str:
    """Match generation.video_runner._slug exactly for stable manifest job IDs."""
    return re.sub(r"[^a-z0-9-]+", "-", value.lower()).strip("-") or "shot"


def _srt_time(seconds: float) -> str:
    millis = max(0, round(float(seconds) * 1000))
    hours, remainder = divmod(millis, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, ms = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def build_srt(timeline: dict[str, Any]) -> str:
    """Create an SRT subtitle track from dialogue events on the audio timeline."""
    events = [e for e in timeline.get("events", []) if e.get("kind") == "dialogue" and str(e.get("text", "")).strip()]
    events.sort(key=lambda e: (float(e.get("start_seconds", 0)), str(e.get("event_id", ""))))
    blocks = []
    for index, event in enumerate(events, 1):
        start = float(event.get("start_seconds", 0))
        end = float(event.get("end_seconds", start + float(event.get("duration_seconds", 0))))
        if start < 0 or end <= start:
            raise ValueError(f"invalid subtitle timing for {event.get('event_id', index)}")
        text = str(event["text"]).replace("-->", "→").replace("\r", " ").replace("\n", " ").strip()
        blocks.append(f"{index}\n{_srt_time(start)} --> {_srt_time(end)}\n{text}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def build_assembly_command(
    shots_document: Any,
    video_manifest: dict[str, Any],
    output: str,
    audio_file: str | None = None,
    subtitles_file: str | None = None,
    ffmpeg: str = "ffmpeg",
    width: int = 1920,
    height: int = 1080,
    fps: int = 24,
) -> tuple[list[str], dict[str, Any]]:
    """Build an FFmpeg filter-graph command in storyboard order.

    Every clip is normalized to a common canvas/FPS and trimmed to its planned
    shot duration before concatenation. The function does not download remote
    ComfyUI output URLs; FFmpeg must be able to access each URI directly.
    """
    shots = shots_document.get("shots") if isinstance(shots_document, dict) else shots_document
    if not isinstance(shots, list) or not shots:
        raise ValueError("shots input must contain at least one shot")
    if width < 64 or height < 64 or fps < 1:
        raise ValueError("output width/height must be >=64 and fps must be positive")
    requests = {r.get("job_id"): r for r in video_manifest.get("requests", [])}
    results = {r.get("job_id"): r for r in video_manifest.get("results", [])}
    inputs, filters, video_labels = [], [], []
    total_duration = 0.0
    seen = set()
    for index, shot in enumerate(shots):
        shot_id = shot.get("shot_id")
        if not shot_id or shot_id in seen:
            raise ValueError(f"missing or duplicate shot_id: {shot_id}")
        seen.add(shot_id)
        job_id = f"video-{_shot_slug(shot_id)}"
        request, result = requests.get(job_id), results.get(job_id)
        if request is None or request.get("shot_id") != shot_id:
            raise ValueError(f"video manifest has no matching request for shot {shot_id}")
        if result is None or result.get("status") != "succeeded" or not result.get("output_uri"):
            status = result.get("status") if result else "missing"
            raise ValueError(f"shot {shot_id} has no completed video asset (status: {status})")
        duration = float(shot.get("duration_seconds", request.get("duration_seconds", 0)))
        if duration <= 0:
            raise ValueError(f"shot {shot_id} has invalid duration")
        inputs.extend(["-i", str(result["output_uri"])])
        label = f"v{index}"
        filters.append(
            f"[{index}:v]trim=duration={duration:.3f},setpts=PTS-STARTPTS,"
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p[{label}]"
        )
        video_labels.append(f"[{label}]")
        total_duration += duration
    filters.append(f"{''.join(video_labels)}concat=n={len(video_labels)}:v=1:a=0[vout]")
    command = [ffmpeg, "-y", *inputs]
    next_input = len(shots)
    if audio_file:
        command.extend(["-i", audio_file])
    if subtitles_file:
        command.extend(["-i", subtitles_file])
    command.extend(["-filter_complex", ";".join(filters), "-map", "[vout]"])
    if audio_file:
        command.extend(["-map", f"{next_input}:a:0", "-af", "apad", "-c:a", "aac", "-b:a", "192k"])
    else:
        command.append("-an")
    if subtitles_file:
        subtitle_index = next_input + (1 if audio_file else 0)
        command.extend(["-map", f"{subtitle_index}:s:0", "-c:s", "mov_text"])
    command.extend(["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(fps), "-t", f"{total_duration:.3f}", "-movflags", "+faststart", output])
    metadata = {"shot_count": len(shots), "duration_seconds": round(total_duration, 3),
                "width": width, "height": height, "fps": fps,
                "audio_included": bool(audio_file), "subtitles_included": bool(subtitles_file)}
    return command, metadata


def render_film(shots_document: Any, video_manifest: dict[str, Any], output: Path,
                audio_file: str | None = None, subtitles_file: str | None = None,
                ffmpeg: str = "ffmpeg", width: int = 1920, height: int = 1080,
                fps: int = 24) -> dict[str, Any]:
    command, metadata = build_assembly_command(shots_document, video_manifest, str(output),
        audio_file, subtitles_file, ffmpeg, width, height, fps)
    output.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise RuntimeError(f"FFmpeg assembly failed ({result.returncode}): {result.stderr[-3000:]}")
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError(f"FFmpeg returned success but did not create a non-empty film master: {output}")
    metadata["output_size_bytes"] = output.stat().st_size
    return {"status": "rendered", "output_file": str(output), "metadata": metadata, "command": command}


def main() -> None:
    parser = argparse.ArgumentParser(description="Assemble generated shot clips into a film master.")
    parser.add_argument("shots", type=Path)
    parser.add_argument("video_manifest", type=Path)
    parser.add_argument("--audio", help="Rendered WAV/MP3 mix from audio.mixer")
    parser.add_argument("--subtitles", help="SRT subtitle file")
    parser.add_argument("--timeline", type=Path, help="Generate --subtitles from an audio timeline")
    parser.add_argument("--output", type=Path, default=Path("build/final_film.mp4"))
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--fps", type=int, default=24)
    args = parser.parse_args()
    if args.timeline:
        subtitle_path = args.subtitles and Path(args.subtitles) or args.output.with_suffix(".srt")
        timeline = json.loads(args.timeline.read_text(encoding="utf-8"))
        subtitle_path.parent.mkdir(parents=True, exist_ok=True)
        subtitle_path.write_text(build_srt(timeline), encoding="utf-8")
        args.subtitles = str(subtitle_path)
    shots = json.loads(args.shots.read_text(encoding="utf-8"))
    manifest = json.loads(args.video_manifest.read_text(encoding="utf-8"))
    result = render_film(shots, manifest, args.output, args.audio, args.subtitles,
                         args.ffmpeg, args.width, args.height, args.fps)
    print(f"Rendered {result['metadata']['shot_count']} shots to {result['output_file']} "
          f"({result['metadata']['duration_seconds']:.2f}s).")


if __name__ == "__main__":
    main()
