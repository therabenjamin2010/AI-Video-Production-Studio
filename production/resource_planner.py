"""Read-only workload and resource planning for the end-to-end video pipeline.

This module does not execute jobs, reserve devices, or estimate VRAM. It creates a
transparent stage plan so a future executor can coordinate existing engines without
introducing a second queue.
"""
from __future__ import annotations

import math
from typing import Any


SUPPORTED_BACKENDS = {"mock", "comfyui-workflow", "svd-xt-diffusers"}
SUPPORTED_CONTROL_MODES = {"rgb", "depth", "pose", "edge"}


def _shots_from_document(document: Any) -> list[dict[str, Any]]:
    shots = document.get("shots") if isinstance(document, dict) else document
    if not isinstance(shots, list):
        raise ValueError("shots input must be a list or an object containing a shots list")
    seen: set[str] = set()
    normalized = []
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError("each shot must be an object")
        shot_id = shot.get("shot_id")
        if not isinstance(shot_id, str) or not shot_id.strip():
            raise ValueError("every shot must contain a non-empty shot_id")
        if shot_id in seen:
            raise ValueError(f"duplicate shot_id: {shot_id}")
        seen.add(shot_id)
        duration = shot.get("duration_seconds", 5.0)
        if isinstance(duration, bool) or not isinstance(duration, (int, float)):
            raise ValueError(f"duration_seconds for {shot_id} must be numeric")
        if not math.isfinite(float(duration)) or not 0.1 <= float(duration) <= 3600:
            raise ValueError(f"duration_seconds for {shot_id} must be between 0.1 and 3600")
        normalized.append(shot)
    return normalized


def build_resource_plan(
    shots_document: Any,
    *,
    backend: str = "comfyui-workflow",
    width: int = 832,
    height: int = 480,
    fps: int = 24,
    control_video_mode: str | None = None,
    blender_preview_kind: str = "camera",
    cpu_parallelism: int = 2,
    include_blender_reference_stills: bool = False,
) -> dict[str, Any]:
    """Describe per-shot stages and conservative resource lanes without execution."""
    if backend not in SUPPORTED_BACKENDS:
        raise ValueError(f"backend must be one of {sorted(SUPPORTED_BACKENDS)}")
    for name, value, minimum, maximum in (
        ("width", width, 64, 8192), ("height", height, 64, 8192),
        ("fps", fps, 1, 120), ("cpu_parallelism", cpu_parallelism, 1, 32),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
            raise ValueError(f"{name} must be an integer from {minimum} to {maximum}")
    if control_video_mode is not None and control_video_mode not in SUPPORTED_CONTROL_MODES:
        raise ValueError(f"control_video_mode must be one of {sorted(SUPPORTED_CONTROL_MODES)}")
    if control_video_mode is not None and not include_blender_reference_stills:
        raise ValueError("control_video_mode requires include_blender_reference_stills=True")
    if blender_preview_kind not in {"camera", "character"}:
        raise ValueError("blender_preview_kind must be camera or character")
    shots = _shots_from_document(shots_document)
    tasks: list[dict[str, Any]] = []
    total_output_frames = 0
    total_control_frames = 0
    pixels_per_output_frame = width * height

    for shot in shots:
        shot_id = shot["shot_id"]
        duration = float(shot.get("duration_seconds", 5.0))
        output_frames = max(1, int(round(duration * fps)))
        total_output_frames += output_frames
        if include_blender_reference_stills:
            tasks.append({
                "task_id": f"reference:{shot_id}",
                "shot_id": shot_id,
                "stage": "blender_reference_still",
                "depends_on": [],
                "resource_lane": "blender_render",
                "resource_class": "device_unknown",
                "workload": {"still_frames": 1},
            })
        if control_video_mode is not None:
            total_control_frames += output_frames
            tasks.append({
                "task_id": f"control:{shot_id}",
                "shot_id": shot_id,
                "stage": "blender_control_preview",
                "depends_on": [f"reference:{shot_id}"],
                "resource_lane": "blender_render",
                "resource_class": "device_unknown",
                "workload": {
                    "duration_seconds": duration,
                    "fps": fps,
                    "frames": output_frames,
                    "preview_kind": blender_preview_kind,
                    "resolution": "worker_render_configuration",
                },
            })
            if control_video_mode == "depth":
                tasks.append({
                    "task_id": f"depth:{shot_id}",
                    "shot_id": shot_id,
                    "stage": "depth_estimation",
                    "depends_on": [f"control:{shot_id}"],
                    "resource_lane": "gpu_inference",
                    "resource_class": "gpu_exclusive",
                    "workload": {
                        "input_frames": output_frames,
                        "input_resolution": "from_control_video_metadata_at_runtime",
                    },
                })
        if backend in {"comfyui-workflow", "svd-xt-diffusers"}:
            dependencies = (
                [f"depth:{shot_id}"] if control_video_mode == "depth"
                else [f"control:{shot_id}"] if control_video_mode is not None
                else [f"reference:{shot_id}"] if include_blender_reference_stills
                else []
            )
            tasks.append({
                "task_id": f"video:{shot_id}",
                "shot_id": shot_id,
                "stage": "video_generation",
                "depends_on": dependencies,
                "resource_lane": "gpu_inference",
                "resource_class": "gpu_exclusive",
                "workload": {
                    "duration_seconds": duration,
                    "output_frames": output_frames,
                    "width": width,
                    "height": height,
                    "fps": fps,
                    "output_pixels": output_frames * pixels_per_output_frame,
                    "backend": backend,
                    "conditioning_mode": control_video_mode,
                },
            })
            tasks.append({
                "task_id": f"encode:{shot_id}",
                "shot_id": shot_id,
                "stage": "video_encode_and_qc",
                "depends_on": [f"video:{shot_id}"],
                "resource_lane": "cpu_encode",
                "resource_class": "cpu_bounded",
                "workload": {"output_frames": output_frames, "fps": fps},
            })

    return {
        "schema_version": "1.0.0",
        "plan_type": "read_only_resource_plan",
        "execution_started": False,
        "backend": backend,
        "shot_count": len(shots),
        "profile": {
            "width": width, "height": height, "fps": fps,
            "include_blender_reference_stills": include_blender_reference_stills,
            "control_video_mode": control_video_mode,
            "blender_preview_kind": blender_preview_kind if control_video_mode else None,
        },
        "workload_totals": {
            "video_output_frames": total_output_frames,
            "control_video_frames": total_control_frames,
            "pixels_per_output_frame": pixels_per_output_frame,
            "video_output_pixels": total_output_frames * pixels_per_output_frame,
        },
        "resource_lanes": {
            "blender_render": {
                "max_concurrency": 1,
                "device_assignment": "unknown",
                "policy": "serialize Blender renders until render device and memory behavior are measured",
            },
            "gpu_inference": {
                "max_concurrency": 1,
                "device_assignment": "runtime_detected",
                "policy": "serialize DA3 and video inference by default; increase only after measured capacity tests",
            },
            "cpu_encode": {
                "max_concurrency": cpu_parallelism,
                "device_assignment": "cpu",
                "policy": "bounded parallel encoding; lower if CPU or memory pressure is observed",
            },
        },
        "tasks": tasks,
        "limitations": [
            "No jobs were queued, executed, or reserved.",
            "VRAM, RAM, disk space, render duration, and model loadability are unknown until measured on the target worker.",
            "Blender may share a physical GPU with inference; keep both lanes serialized until device isolation is confirmed.",
            "Frame and pixel counts are deterministic workload measures, not runtime or memory predictions.",
            "ComfyUI may maintain its own queue; this plan does not override or duplicate that queue.",
        ],
    }


def main() -> int:
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Build a read-only video pipeline resource plan.")
    parser.add_argument("shots", type=Path)
    parser.add_argument("--backend", choices=sorted(SUPPORTED_BACKENDS), default="comfyui-workflow")
    parser.add_argument("--width", type=int, default=832)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--control-video-mode", choices=sorted(SUPPORTED_CONTROL_MODES))
    parser.add_argument("--include-blender-reference-stills", action="store_true")
    parser.add_argument("--blender-preview-kind", choices=("camera", "character"), default="camera")
    parser.add_argument("--cpu-parallelism", type=int, default=2)
    parser.add_argument("--output", type=Path, default=Path("build/resource_plan.json"))
    args = parser.parse_args()
    document = json.loads(args.shots.read_text(encoding="utf-8"))
    plan = build_resource_plan(
        document, backend=args.backend, width=args.width, height=args.height,
        fps=args.fps, control_video_mode=args.control_video_mode,
        blender_preview_kind=args.blender_preview_kind,
        include_blender_reference_stills=args.include_blender_reference_stills,
        cpu_parallelism=args.cpu_parallelism,
    )
    rendered = json.dumps(plan, indent=2, ensure_ascii=False) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered, encoding="utf-8")
    print(f"Planned {len(plan['tasks'])} task(s) across {plan['shot_count']} shot(s); execution_started=false.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
