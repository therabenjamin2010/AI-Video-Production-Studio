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


def _registered_3d_assets(document: Any, project_root: str | None, project_id: str | None = None) -> dict[str, dict[str, Any]]:
    if document is None:
        return {}
    records = document.get("assets") if isinstance(document, dict) else document
    if not isinstance(records, list):
        raise ValueError("3D asset registry must contain an assets array")
    from pathlib import Path
    root = Path(project_root or ".").resolve()
    assets: dict[str, dict[str, Any]] = {}
    for record in records:
        if not isinstance(record, dict) or record.get("asset_type", "3d_scene") != "3d_scene":
            continue
        asset_id = record.get("asset_id")
        if not isinstance(asset_id, str) or not asset_id.strip() or asset_id in assets:
            raise ValueError("3D asset registry requires unique non-empty asset_id values")
        if project_id is not None and record.get("project_id") != project_id:
            raise ValueError(f"3D asset {asset_id} belongs to a different project")
        if record.get("status") not in {"available", "approved"}:
            continue
        uri = record.get("uri")
        if not isinstance(uri, str) or not uri.strip() or Path(uri).is_absolute():
            raise ValueError(f"3D asset {asset_id} requires a project-relative GLB uri")
        asset_path = (root / uri).resolve()
        if not asset_path.is_relative_to(root):
            raise ValueError(f"3D asset {asset_id} uri escapes the project root")
        if asset_path.suffix.lower() != ".glb" or not asset_path.is_file() or asset_path.stat().st_size > 512 * 1024 * 1024:
            raise ValueError(f"3D asset {asset_id} must reference an existing GLB no larger than 512 MiB")
        with asset_path.open("rb") as stream:
            header = stream.read(12)
        if len(header) < 12 or header[:4] != b"glTF" or int.from_bytes(header[4:8], "little") != 2:
            raise ValueError(f"3D asset {asset_id} is not a valid GLB 2.0 file")
        preferred_engine = record.get("preferred_engine", "blender")
        if preferred_engine not in {"blender", "threejs"}:
            raise ValueError(f"3D asset {asset_id} preferred_engine must be blender or threejs")
        scene_id, shot_id = record.get("scene_id"), record.get("shot_id")
        if scene_id is not None and not isinstance(scene_id, str):
            raise ValueError(f"3D asset {asset_id} scene_id must be a string or null")
        if shot_id is not None and not isinstance(shot_id, str):
            raise ValueError(f"3D asset {asset_id} shot_id must be a string or null")
        assets[asset_id] = {"asset_id": asset_id, "uri": uri, "status": record["status"],
                            "preferred_engine": preferred_engine, "scene_id": scene_id, "shot_id": shot_id}
    return assets


def _select_shot_route(shot: dict[str, Any], registered_assets: dict[str, dict[str, Any]]) -> dict[str, Any]:
    requirements = shot.get("production_requirements", {})
    if not isinstance(requirements, dict):
        raise ValueError("production_requirements must be an object when supplied")
    supported = {"requires_precise_3d_geometry", "requires_repeatable_camera",
                 "requires_physical_interaction", "requires_rigged_character_motion",
                 "requires_lightweight_3d", "requires_motion_graphics",
                 "requires_realtime_environment"}
    unknown = set(requirements) - supported
    if unknown:
        raise ValueError(f"unsupported production_requirements: {sorted(unknown)}")
    if any(not isinstance(value, bool) for value in requirements.values()):
        raise ValueError("production_requirements values must be boolean")
    asset_ids = shot.get("reusable_3d_asset_ids", [])
    if not isinstance(asset_ids, list) or any(not isinstance(item, str) or not item.strip() for item in asset_ids):
        raise ValueError("reusable_3d_asset_ids must be an array of non-empty strings")
    if len(asset_ids) != len(set(asset_ids)):
        raise ValueError("reusable_3d_asset_ids must not contain duplicates")
    if not asset_ids:
        scene_id = shot.get("scene_id")
        asset_ids = sorted(asset_id for asset_id, asset in registered_assets.items()
                           if asset.get("shot_id") == shot.get("shot_id")
                           or (scene_id is not None and asset.get("shot_id") is None
                               and asset.get("scene_id") == scene_id))
    missing = sorted(set(asset_ids) - set(registered_assets))
    if missing:
        raise ValueError(f"shot {shot.get('shot_id')} references unavailable or unregistered 3D assets: {missing}")
    reasons = sorted(key for key, enabled in requirements.items() if enabled)
    blender_only = {"requires_precise_3d_geometry", "requires_physical_interaction",
                    "requires_rigged_character_motion"}
    threejs_capable = {"requires_repeatable_camera", "requires_lightweight_3d",
                       "requires_motion_graphics", "requires_realtime_environment"}
    if any(requirements.get(key, False) for key in blender_only):
        route, reason, engine = "blender_assisted", "advanced_3d_capability_required", "blender"
    elif asset_ids and all(registered_assets[item].get("preferred_engine") == "threejs" for item in asset_ids):
        route, reason, engine = "reusable_3d", "validated_threejs_compatible_assets", "threejs"
    elif asset_ids:
        route, reason, engine = "reusable_3d", "validated_blender_assets", "blender"
    elif any(requirements.get(key, False) for key in threejs_capable):
        route, reason, engine = "threejs_assisted", "lightweight_3d_capability_required", "threejs"
    else:
        route, reason, engine = "direct_ai", "no_3d_requirement_or_asset", "wan"
    return {"route": route, "reason": reason, "requirements": reasons,
            "execution_engine": engine, "reusable_3d_asset_ids": asset_ids,
            "blender_reference_required": engine == "blender",
            "threejs_reference_required": engine == "threejs"}


def _build_execution_schedule(tasks: list[dict[str, Any]], *, parallel_device_isolation: bool) -> list[dict[str, Any]]:
    """Create deterministic dependency-ready batches without launching work.

    By default Blender and GPU inference share one conservative accelerator lock.
    Parallel device isolation is an explicit opt-in that is valid only after the
    operator has measured and confirmed separate render/inference devices.
    """
    pending = {task["task_id"]: task for task in tasks}
    completed: set[str] = set()
    batches: list[dict[str, Any]] = []
    while pending:
        ready = [task for task in pending.values()
                 if set(task.get("depends_on", [])) <= completed]
        if not ready:
            raise ValueError("resource plan contains a dependency cycle or missing task dependency")
        selected: list[dict[str, Any]] = []
        occupied: set[str] = set()
        for task in ready:
            lane = task.get("resource_lane", "cpu")
            if lane in {"blender_render", "threejs_render", "gpu_inference"}:
                group = lane if parallel_device_isolation else "shared_accelerator"
            else:
                group = lane
            if group in occupied:
                continue
            selected.append(task)
            occupied.add(group)
        if not selected:
            raise ValueError("resource scheduler could not select a dependency-ready task")
        batches.append({
            "batch": len(batches) + 1,
            "task_ids": [task["task_id"] for task in selected],
            "resource_groups": sorted(occupied),
            "can_run_concurrently": len(selected) > 1,
        })
        for task in selected:
            task_id = task["task_id"]
            completed.add(task_id)
            pending.pop(task_id)
    return batches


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
    asset_registry_document: Any = None,
    project_root: str | None = None,
    project_id: str | None = None,
    parallel_device_isolation: bool = False,
) -> dict[str, Any]:
    """Describe per-shot stages and conservative resource lanes without execution."""
    if not isinstance(parallel_device_isolation, bool):
        raise ValueError("parallel_device_isolation must be boolean")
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
    if blender_preview_kind not in {"camera", "character"}:
        raise ValueError("blender_preview_kind must be camera or character")
    shots = _shots_from_document(shots_document)
    registered_assets = _registered_3d_assets(asset_registry_document, project_root, project_id)
    tasks: list[dict[str, Any]] = []
    route_decisions: list[dict[str, Any]] = []
    total_output_frames = 0
    total_control_frames = 0
    pixels_per_output_frame = width * height

    for shot in shots:
        shot_id = shot["shot_id"]
        route = _select_shot_route(shot, registered_assets)
        route_decisions.append({"shot_id": shot_id, **route})
        duration = float(shot.get("duration_seconds", 5.0))
        output_frames = max(1, int(round(duration * fps)))
        total_output_frames += output_frames
        if route["execution_engine"] == "threejs":
            tasks.append({
                "task_id": f"threejs:{shot_id}", "shot_id": shot_id,
                "stage": "threejs_final_shot_video", "depends_on": [],
                "resource_lane": "threejs_render", "resource_class": "browser_webgl_device_unknown",
                "workload": {"duration_seconds": duration, "output_frames": output_frames,
                             "width": width, "height": height, "fps": fps,
                             "reusable_3d_asset_ids": route["reusable_3d_asset_ids"],
                             "requirements": route["requirements"]},
            })
            tasks.append({
                "task_id": f"encode:{shot_id}", "shot_id": shot_id,
                "stage": "video_encode_and_qc", "depends_on": [f"threejs:{shot_id}"],
                "resource_lane": "cpu_encode", "resource_class": "cpu_bounded",
                "workload": {"output_frames": output_frames, "fps": fps},
            })
            continue

        if route["execution_engine"] == "blender":
            tasks.append({
                "task_id": f"blender:{shot_id}",
                "shot_id": shot_id,
                "stage": "blender_final_shot_video",
                "depends_on": [],
                "resource_lane": "blender_render",
                "resource_class": "device_unknown",
                "workload": {
                    "duration_seconds": duration, "output_frames": output_frames,
                    "width": width, "height": height, "fps": fps,
                    "reusable_3d_asset_ids": route["reusable_3d_asset_ids"],
                    "requirements": route["requirements"],
                },
            })
            tasks.append({
                "task_id": f"encode:{shot_id}", "shot_id": shot_id,
                "stage": "video_encode_and_qc", "depends_on": [f"blender:{shot_id}"],
                "resource_lane": "cpu_encode", "resource_class": "cpu_bounded",
                "workload": {"output_frames": output_frames, "fps": fps},
            })
            continue

        # Backward-compatible explicit reference-conditioning mode for direct Wan shots.
        legacy_blender_reference = include_blender_reference_stills
        if legacy_blender_reference:
            tasks.append({
                "task_id": f"reference:{shot_id}", "shot_id": shot_id,
                "stage": "blender_reference_still", "depends_on": [],
                "resource_lane": "blender_render", "resource_class": "device_unknown",
                "workload": {"still_frames": 1},
            })
        video_dependencies = []
        if control_video_mode is not None and legacy_blender_reference:
            total_control_frames += output_frames
            tasks.append({
                "task_id": f"control:{shot_id}", "shot_id": shot_id,
                "stage": "blender_control_preview", "depends_on": [f"reference:{shot_id}"],
                "resource_lane": "blender_render", "resource_class": "device_unknown",
                "workload": {"duration_seconds": duration, "fps": fps, "frames": output_frames,
                             "preview_kind": blender_preview_kind, "resolution": "worker_render_configuration"},
            })
            video_dependencies = [f"control:{shot_id}"]
            if control_video_mode == "depth":
                tasks.append({
                    "task_id": f"depth:{shot_id}", "shot_id": shot_id,
                    "stage": "depth_estimation", "depends_on": [f"control:{shot_id}"],
                    "resource_lane": "gpu_inference", "resource_class": "gpu_exclusive",
                    "workload": {"input_frames": output_frames,
                                 "input_resolution": "from_control_video_metadata_at_runtime"},
                })
                video_dependencies = [f"depth:{shot_id}"]
        elif legacy_blender_reference:
            video_dependencies = [f"reference:{shot_id}"]
        if backend in {"comfyui-workflow", "svd-xt-diffusers"}:
            tasks.append({
                "task_id": f"video:{shot_id}", "shot_id": shot_id,
                "stage": "video_generation", "depends_on": video_dependencies,
                "resource_lane": "gpu_inference", "resource_class": "gpu_exclusive",
                "workload": {
                    "duration_seconds": duration, "output_frames": output_frames,
                    "width": width, "height": height, "fps": fps,
                    "output_pixels": output_frames * pixels_per_output_frame,
                    "backend": backend,
                    "conditioning_mode": control_video_mode if legacy_blender_reference else None,
                },
            })
            tasks.append({
                "task_id": f"encode:{shot_id}", "shot_id": shot_id,
                "stage": "video_encode_and_qc", "depends_on": [f"video:{shot_id}"],
                "resource_lane": "cpu_encode", "resource_class": "cpu_bounded",
                "workload": {"output_frames": output_frames, "fps": fps},
            })

    execution_schedule = _build_execution_schedule(tasks, parallel_device_isolation=parallel_device_isolation)
    return {
        "schema_version": "1.1.0",
        "plan_type": "read_only_hybrid_execution_schedule",
        "execution_model": "per_shot_engine_selection",
        "execution_started": False,
        "backend": backend,
        "shot_count": len(shots),
        "routing_policy": "automatic_conservative",
        "execution_schedule": execution_schedule,
        "parallel_device_isolation": parallel_device_isolation,
        "route_decisions": route_decisions,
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
            "threejs_render": {
                "max_concurrency": 1,
                "device_assignment": "unknown",
                "policy": "serialize browser WebGL renders with other accelerator work until target-device behavior is measured",
            },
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
            "This schedule is a deterministic dispatch plan only; no jobs were queued, executed, or reserved.",
            "Automatic routing prioritizes Blender-only physical/rigged/precision requirements, then Three.js lightweight 3D requirements, then validated reusable-asset engine preference; missing hints default to direct AI generation.",
            "Three.js uses a browser WebGL renderer; target browser, WebGL, memory and codec support must be preflighted before execution.",
            "Reusable 3D assets are checked against the supplied registry and on-disk GLB files before routing.",
            "VRAM, RAM, disk space, render duration, and model loadability are unknown until measured on the target worker.",
            "Blender, Three.js WebGL and GPU inference share one exclusive accelerator schedule lock unless parallel_device_isolation is explicitly enabled after separate-device measurements.",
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
    parser.add_argument("--asset-registry", type=Path, default=None)
    parser.add_argument("--project-root", type=Path, default=Path("."))
    parser.add_argument("--project-id", default=None)
    parser.add_argument("--parallel-device-isolation", action="store_true", help="Allow Blender and GPU inference in the same batch only after separate devices have been measured and confirmed.")
    parser.add_argument("--blender-preview-kind", choices=("camera", "character"), default="camera")
    parser.add_argument("--cpu-parallelism", type=int, default=2)
    parser.add_argument("--output", type=Path, default=Path("build/resource_plan.json"))
    args = parser.parse_args()
    document = json.loads(args.shots.read_text(encoding="utf-8"))
    registry = (json.loads(args.asset_registry.read_text(encoding="utf-8"))
                if args.asset_registry and args.asset_registry.is_file() else None)
    plan = build_resource_plan(
        document, backend=args.backend, width=args.width, height=args.height,
        fps=args.fps, control_video_mode=args.control_video_mode,
        blender_preview_kind=args.blender_preview_kind,
        include_blender_reference_stills=args.include_blender_reference_stills,
        asset_registry_document=registry, project_root=str(args.project_root), project_id=args.project_id,
        cpu_parallelism=args.cpu_parallelism, parallel_device_isolation=args.parallel_device_isolation,
    )
    rendered = json.dumps(plan, indent=2, ensure_ascii=False) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered, encoding="utf-8")
    print(f"Planned {len(plan['tasks'])} task(s) across {plan['shot_count']} shot(s); execution_started=false.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
