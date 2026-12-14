#!/usr/bin/env python3
"""Assemble genuinely independent Wan clips without looping short source footage."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def probe_video(path: Path, ffprobe: str = "ffprobe") -> dict[str, Any]:
    command = [
        ffprobe, "-v", "error", "-show_entries",
        "format=duration:stream=codec_type,codec_name,width,height",
        "-of", "json", str(path),
    ]
    completed = subprocess.run(command, capture_output=True, text=True, check=True)
    data = json.loads(completed.stdout)
    stream = next((item for item in data.get("streams", [])
                   if item.get("codec_type") == "video"), None)
    duration = float(data.get("format", {}).get("duration", 0) or 0)
    if stream is None or duration <= 0:
        raise ValueError(f"Input is not a readable video with positive duration: {path}")
    return {
        "duration_seconds": duration,
        "width": int(stream.get("width", 0)),
        "height": int(stream.get("height", 0)),
        "codec": stream.get("codec_name"),
    }


def build_assembly_command(
    clips: list[Path],
    durations: list[float],
    output: Path,
    width: int = 1280,
    height: int = 720,
    fps: int = 16,
    ffmpeg: str = "ffmpeg",
) -> list[str]:
    if len(clips) < 2 or len(clips) != len(durations):
        raise ValueError("At least two clips and one duration per clip are required.")
    if any(value <= 0 for value in durations):
        raise ValueError("Every source shot must have a positive usable duration.")
    command = [ffmpeg, "-y"]
    for clip in clips:
        command += ["-i", str(clip)]
    filters = []
    for index, duration in enumerate(durations):
        filters.append(
            f"[{index}:v]trim=duration={duration:.6f},setpts=PTS-STARTPTS,"
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
            f"fps={fps},setsar=1[v{index}]"
        )
    concat = "".join(f"[v{index}]" for index in range(len(clips)))
    concat += f"concat=n={len(clips)}:v=1:a=0[outv]"
    command += [
        "-filter_complex", ";".join(filters + [concat]),
        "-map", "[outv]", "-an", "-c:v", "libx264",
        "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(output),
    ]
    return command


def assemble(
    shot_paths: list[str | Path],
    output: str | Path,
    max_seconds_per_shot: float = 3.0,
    allow_duplicate_content: bool = False,
    ffmpeg: str = "ffmpeg",
    ffprobe: str = "ffprobe",
) -> dict[str, Any]:
    if max_seconds_per_shot <= 0:
        raise ValueError("max_seconds_per_shot must be positive.")
    clips = [Path(item).resolve() for item in shot_paths]
    if len(clips) < 2:
        raise ValueError("Multi-shot assembly requires at least two independent clips.")
    for clip in clips:
        if not clip.is_file() or clip.stat().st_size < 1024:
            raise ValueError(f"Missing or undersized source clip: {clip}")
    hashes = [sha256(clip) for clip in clips]
    if len(set(hashes)) != len(hashes) and not allow_duplicate_content:
        raise ValueError("Duplicate source content detected; provide independently generated shots.")

    probes = [probe_video(clip, ffprobe) for clip in clips]
    # Never loop a short clip to make it appear longer. Use the real available
    # duration, capped by the requested maximum for each shot.
    durations = [min(max_seconds_per_shot, item["duration_seconds"]) for item in probes]
    target = Path(output).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    command = build_assembly_command(clips, durations, target, ffmpeg=ffmpeg)
    subprocess.run(command, check=True)

    output_probe = probe_video(target, ffprobe)
    expected_duration = sum(durations)
    if abs(output_probe["duration_seconds"] - expected_duration) > max(0.25, expected_duration * 0.08):
        raise RuntimeError(
            f"Output duration mismatch: expected about {expected_duration:.3f}s, "
            f"got {output_probe['duration_seconds']:.3f}s"
        )
    report = {
        "status": "MULTI_SHOT_ASSEMBLY_PASSED",
        "shot_count": len(clips),
        "independent_source_hashes": len(set(hashes)),
        "shots": [
            {
                "shot_number": index + 1,
                "file": clip.name,
                "bytes": clip.stat().st_size,
                "sha256": digest,
                "source_probe": probes[index],
                "assembled_duration_seconds": durations[index],
            }
            for index, (clip, digest) in enumerate(zip(clips, hashes))
        ],
        "output": str(target),
        "expected_duration_seconds": expected_duration,
        "output_probe": output_probe,
        "source_looping": False,
    }
    target.with_suffix(target.suffix + ".report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shot", action="append", required=True,
                        help="Input clip; repeat once per independently generated shot.")
    parser.add_argument("--duration", type=float, default=3.0,
                        help="Maximum seconds to use from each clip; shorter clips stay short.")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-duplicate-content", action="store_true")
    args = parser.parse_args()
    report = assemble(args.shot, args.output, args.duration, args.allow_duplicate_content)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
