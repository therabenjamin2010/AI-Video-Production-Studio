"""Create platform-neutral aspect-ratio exports from a reviewed master film."""
from __future__ import annotations
import argparse
import json
import subprocess
from pathlib import Path
from typing import Any

EXPORT_PROFILES = {
    "landscape_1080p": {"width": 1920, "height": 1080, "fps": 24},
    "vertical_1080p": {"width": 1080, "height": 1920, "fps": 30},
    "square_1080p": {"width": 1080, "height": 1080, "fps": 30},
}


def build_export_command(source: str, output: str, profile: str,
                         ffmpeg: str = "ffmpeg", fit: str = "pad") -> list[str]:
    if profile not in EXPORT_PROFILES:
        raise ValueError(f"unknown export profile: {profile}")
    if fit not in {"pad", "crop"}:
        raise ValueError("fit must be pad or crop")
    spec = EXPORT_PROFILES[profile]
    width, height, fps = spec["width"], spec["height"], spec["fps"]
    if fit == "pad":
        video_filter = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}")
    else:
        video_filter = (f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                        f"crop={width}:{height},setsar=1,fps={fps}")
    return [ffmpeg, "-y", "-i", source, "-vf", video_filter,
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", output]


def build_export_plan(source: str, output_dir: str | Path,
                      profiles: list[str] | None = None, fit: str = "pad") -> dict[str, Any]:
    selected = profiles or list(EXPORT_PROFILES)
    if len(set(selected)) != len(selected):
        raise ValueError("export profiles must be unique")
    exports = []
    root = Path(output_dir)
    for profile in selected:
        if profile not in EXPORT_PROFILES:
            raise ValueError(f"unknown export profile: {profile}")
        output = root / f"{profile}.mp4"
        exports.append({"profile": profile, "output": str(output),
                        "spec": EXPORT_PROFILES[profile],
                        "fit": fit, "command": build_export_command(source, str(output), profile, fit=fit)})
    return {"schema_version": "1.0.0", "source_master": source,
            "exports": exports,
            "review_required": fit == "crop",
            "limitations": ["Center crop does not perform intelligent reframing or subject tracking.",
                "Check subtitles, titles, faces and action safe areas in each aspect ratio.",
                "Platform upload and publication are not performed."]}


def render_exports(source: Path, output_dir: Path, profiles: list[str] | None = None,
                   ffmpeg: str = "ffmpeg", fit: str = "pad") -> dict[str, Any]:
    if not source.is_file():
        raise FileNotFoundError(f"master film not found: {source}")
    selected = profiles or list(EXPORT_PROFILES)
    output_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for profile in selected:
        output = output_dir / f"{profile}.mp4"
        command = build_export_command(str(source), str(output), profile, ffmpeg, fit)
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode:
            raise RuntimeError(f"FFmpeg export failed for {profile}: {result.stderr[-2000:]}")
        if not output.is_file() or output.stat().st_size == 0:
            raise RuntimeError(f"FFmpeg returned success but did not create a non-empty {profile} export: {output}")
        results.append({"profile": profile, "status": "rendered", "output": str(output),
                        "size_bytes": output.stat().st_size})
    return {"status": "rendered", "source_master": str(source), "exports": results}


def main() -> None:
    parser = argparse.ArgumentParser(description="Render landscape, vertical and square derivatives.")
    parser.add_argument("master", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("build/exports"))
    parser.add_argument("--profiles", nargs="+", choices=sorted(EXPORT_PROFILES))
    parser.add_argument("--fit", choices=["pad", "crop"], default="pad")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--output-plan", type=Path, default=Path("build/export_plan.json"))
    args = parser.parse_args()
    if args.plan_only:
        plan = build_export_plan(str(args.master), args.output_dir, args.profiles, args.fit)
        args.output_plan.parent.mkdir(parents=True, exist_ok=True)
        args.output_plan.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
        print(f"Created export plan for {len(plan['exports'])} profiles.")
    else:
        report = render_exports(args.master, args.output_dir, args.profiles, args.ffmpeg, args.fit)
        print(f"Rendered {len(report['exports'])} platform-neutral exports.")


if __name__ == "__main__":
    main()
