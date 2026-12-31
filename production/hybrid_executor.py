"""Approved per-shot hybrid execution: native Blender final clips + Wan AI clips.

Engine jobs are dispatched from the resource plan; this module never guesses routing.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from production.scene_continuity import apply_scene_continuity


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", value.lower()).strip("-") or "shot"


def _shot_list(document: Any) -> list[dict[str, Any]]:
    shots = document.get("shots") if isinstance(document, dict) else document
    if not isinstance(shots, list) or not shots:
        raise ValueError("shots document must contain a non-empty shots array")
    ids = [item.get("shot_id") for item in shots if isinstance(item, dict)]
    if len(ids) != len(shots) or any(not isinstance(value, str) or not value.strip() for value in ids):
        raise ValueError("every shot must have a non-empty shot_id")
    if len(ids) != len(set(ids)):
        raise ValueError("shots document contains duplicate shot IDs")
    return shots


def partition_shots(shots_document: Any, resource_plan: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Partition shots using the planner's authoritative per-shot engine decisions."""
    shots = _shot_list(shots_document)
    decisions = resource_plan.get("route_decisions")
    if not isinstance(decisions, list):
        raise ValueError("resource plan has no route_decisions array")
    by_id = {item.get("shot_id"): item for item in decisions if isinstance(item, dict)}
    if set(by_id) != {shot["shot_id"] for shot in shots}:
        raise ValueError("resource plan shot IDs do not exactly match storyboard shot IDs")
    blender, wan = [], []
    for shot in shots:
        engine = by_id[shot["shot_id"]].get("execution_engine")
        if engine == "blender":
            blender.append(shot)
        elif engine == "wan":
            wan.append(shot)
        else:
            raise ValueError(f"shot {shot['shot_id']} has an unsupported execution engine: {engine}")
    return blender, wan


def partition_shots_by_engine(shots_document: Any, resource_plan: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Return Blender, Three.js and Wan shot lists in storyboard order."""
    shots = _shot_list(shots_document)
    decisions = resource_plan.get("route_decisions")
    if not isinstance(decisions, list):
        raise ValueError("resource plan has no route_decisions array")
    by_id = {item.get("shot_id"): item for item in decisions if isinstance(item, dict)}
    if set(by_id) != {shot["shot_id"] for shot in shots}:
        raise ValueError("resource plan shot IDs do not exactly match storyboard shot IDs")
    grouped = {"blender": [], "threejs": [], "wan": []}
    for shot in shots:
        engine = by_id[shot["shot_id"]].get("execution_engine")
        if engine not in grouped:
            raise ValueError(f"shot {shot['shot_id']} has an unsupported execution engine: {engine}")
        grouped[engine].append(shot)
    return grouped["blender"], grouped["threejs"], grouped["wan"]


def _overlay_storyboard_shots(scene_manifest: dict[str, Any], storyboard_shots: list[dict[str, Any]], *, width: int, height: int, fps: int) -> dict[str, Any]:
    """Preserve 3D scene data while enriching matching shots with storyboard timing/locks."""
    if not isinstance(scene_manifest, dict) or not isinstance(scene_manifest.get("shots"), list):
        raise ValueError("Blender scene manifest must contain a shots array")
    storyboard = {item["shot_id"]: item for item in storyboard_shots}
    manifest = dict(scene_manifest)
    merged, seen = [], set()
    for original in scene_manifest["shots"]:
        shot_id = original.get("shot_id") if isinstance(original, dict) else None
        if shot_id not in storyboard:
            continue
        source = storyboard[shot_id]
        item = dict(original)
        item["width"], item["height"], item["fps"] = width, height, fps
        for key, value in source.items():
            if key in {"camera", "continuity", "continuity_context", "generation", "production_requirements"} and isinstance(value, dict):
                item[key] = {**(item.get(key) if isinstance(item.get(key), dict) else {}), **value}
            else:
                item[key] = value
        merged.append(item)
        seen.add(shot_id)
    missing = set(storyboard) - seen
    if missing:
        raise ValueError(f"Blender scene manifest is missing routed shots: {sorted(missing)}")
    manifest["shots"] = merged
    return manifest


def _validate_mp4(path: Path) -> None:
    if not path.is_file() or path.stat().st_size <= 12:
        raise ValueError(f"rendered shot clip is missing or empty: {path}")
    with path.open("rb") as stream:
        signature = stream.read(12)
    if signature[4:8] != b"ftyp":
        raise ValueError(f"rendered shot clip is not a valid MP4: {path}")


def _blender_manifest_entries(root: Path, blender_report: dict[str, Any], shots: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    report_by_id = {item.get("shot_id"): item for item in blender_report.get("results", []) if isinstance(item, dict)}
    requests, results = [], []
    for shot in shots:
        shot_id = shot["shot_id"]
        entry = report_by_id.get(shot_id)
        final_video = entry.get("final_video") if entry else None
        if not isinstance(final_video, dict) or final_video.get("status") != "rendered":
            raise RuntimeError(f"Blender did not produce a final video for routed shot {shot_id}")
        relative = final_video.get("output")
        if not isinstance(relative, str) or Path(relative).is_absolute() or ".." in Path(relative).parts:
            raise ValueError(f"Blender output path for {shot_id} is not project-relative")
        clip = (root / relative).resolve()
        if not clip.is_relative_to(root.resolve()):
            raise ValueError(f"Blender output path for {shot_id} escapes the project root")
        _validate_mp4(clip)
        job_id = f"video-{_slug(shot_id)}"
        requests.append({
            "job_id": job_id, "project_id": shot.get("project_id", blender_report.get("project_id")),
            "scene_id": shot["scene_id"], "shot_id": shot_id,
            "duration_seconds": float(shot.get("duration_seconds", final_video["duration_seconds"])),
            "width": int(final_video["width"]), "height": int(final_video["height"]),
            "fps": int(final_video["fps"]), "backend": "blender",
            "engine": "blender", "quality_mode": "native_3d",
        })
        results.append({
            "job_id": job_id, "backend": "blender", "status": "succeeded",
            "output_uri": str(clip), "model_name": "Blender",
            "message": "Final MP4 rendered from approved project GLB assets.",
        })
    return requests, results


def _threejs_manifest_entries(root: Path, report: dict[str, Any], shots: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    report_by_id = {item.get("shot_id"): item for item in report.get("results", []) if isinstance(item, dict)}
    requests, results = [], []
    for shot in shots:
        entry = report_by_id.get(shot["shot_id"])
        if not entry or entry.get("status") != "rendered":
            raise RuntimeError(f"Three.js did not produce a final video for routed shot {shot['shot_id']}")
        relative = entry.get("output")
        if not isinstance(relative, str) or Path(relative).is_absolute() or ".." in Path(relative).parts:
            raise ValueError(f"Three.js output path for {shot['shot_id']} is not project-relative")
        clip = (root / relative).resolve()
        if not clip.is_relative_to(root.resolve()):
            raise ValueError(f"Three.js output path for {shot['shot_id']} escapes the project root")
        _validate_mp4(clip)
        job_id = f"video-{_slug(shot['shot_id'])}"
        requests.append({
            "job_id": job_id, "project_id": shot.get("project_id", report.get("project_id")),
            "scene_id": shot["scene_id"], "shot_id": shot["shot_id"],
            "duration_seconds": float(shot.get("duration_seconds", entry["duration_seconds"])),
            "width": int(entry["width"]), "height": int(entry["height"]),
            "fps": int(entry["fps"]), "backend": "threejs",
            "engine": "threejs", "quality_mode": "realtime_3d",
        })
        results.append({
            "job_id": job_id, "backend": "threejs", "status": "succeeded",
            "output_uri": str(clip), "model_name": "Three.js",
            "message": "Final MP4 rendered from the shared scene manifest and approved GLB assets.",
        })
    return requests, results


def execute_hybrid(
    root: Path,
    shots_document: Any,
    resource_plan: dict[str, Any],
    *,
    project_id: str,
    blender_manifest: Path,
    output_dir: Path,
    backend: str,
    workflow_template: Path | None,
    server: str,
    width: int,
    height: int,
    fps: int,
    quality_mode: str,
    reference_map: Path | None = None,
    shot_reference_map: Path | None = None,
    character_bibles: Path | None = None,
    environment_bibles: Path | None = None,
    reference_image: Path | None = None,
    blender_preview_manifest: Path | None = None,
    blender_preview_kind: str = "camera",
    control_video_mode: str = "rgb",
    continuity_manifest: Path | None = None,
    timeout: float = 1800,
    poll_interval: float = 2,
    approved: bool = False,
    execute: bool = False,
) -> dict[str, Any]:
    """Execute dependency-ready shot batches from the planner's schedule."""
    from concurrent.futures import ThreadPoolExecutor

    root, output_dir = root.resolve(), output_dir.resolve()
    if not output_dir.is_relative_to(root):
        raise ValueError("hybrid output directory must be inside the project root")
    shots_document, computed_continuity_manifest = apply_scene_continuity(
        shots_document, width=width, height=height, fps=fps
    )
    if continuity_manifest is not None:
        supplied_path = continuity_manifest if continuity_manifest.is_absolute() else root / continuity_manifest
        supplied_path = supplied_path.resolve()
        if not supplied_path.is_relative_to(root) or not supplied_path.is_file():
            raise FileNotFoundError("continuity manifest must be an existing project-local file")
        supplied = json.loads(supplied_path.read_text(encoding="utf-8"))
        expected = {item["scene_id"]: item["continuity_fingerprint"] for item in computed_continuity_manifest["scenes"]}
        actual = {item["scene_id"]: item["continuity_fingerprint"] for item in supplied.get("scenes", [])}
        if (supplied.get("project_id") not in (None, project_id) or actual != expected
                or supplied.get("scenes") != computed_continuity_manifest["scenes"]
                or supplied.get("shots") != computed_continuity_manifest["shots"]):
            raise ValueError("approved continuity manifest does not match the current storyboard locks")
        computed_continuity_manifest = supplied
    continuity_manifest_data = computed_continuity_manifest
    shots = _shot_list(shots_document)
    blender_shots, threejs_shots, wan_shots = partition_shots_by_engine(shots_document, resource_plan)
    requires_approval = bool(blender_shots or threejs_shots) or (bool(wan_shots) and backend != "mock")
    if requires_approval and (approved is not True or execute is not True):
        raise ValueError("real hybrid execution requires approved=true and execute=true after the workflow human-approval gate")
    if wan_shots and backend == "comfyui-workflow" and (workflow_template is None or not workflow_template.is_file()):
        raise FileNotFoundError("Wan-routed shots require a readable ComfyUI workflow template")

    shot_by_id = {item["shot_id"]: item for item in shots}
    schedule = resource_plan.get("execution_schedule")
    if not isinstance(schedule, list) or not schedule:
        raise ValueError("resource plan has no executable dependency schedule")
    parallel_isolation = resource_plan.get("parallel_device_isolation") is True
    blender_manifest_path = blender_manifest if blender_manifest.is_absolute() else root / blender_manifest
    blender_manifest_path = blender_manifest_path.resolve()
    blender_scene_manifest = None
    if blender_shots or threejs_shots:
        if not blender_manifest_path.is_relative_to(root) or not blender_manifest_path.is_file():
            raise FileNotFoundError("3D-routed shots require a project-local shared 3D scene manifest")
        blender_scene_manifest = json.loads(blender_manifest_path.read_text(encoding="utf-8"))
        if blender_scene_manifest.get("project_id") != project_id:
            raise ValueError("Blender scene manifest project_id does not match")

    blender_requests: list[dict[str, Any]] = []
    blender_results: list[dict[str, Any]] = []
    threejs_requests: list[dict[str, Any]] = []
    threejs_results: list[dict[str, Any]] = []
    wan_requests: list[dict[str, Any]] = []
    wan_results: list[dict[str, Any]] = []
    completed_batches = []
    completed_task_ids: set[str] = set()
    routed_blender = {item["shot_id"] for item in blender_shots}
    routed_threejs = {item["shot_id"] for item in threejs_shots}
    routed_wan = {item["shot_id"] for item in wan_shots}
    seen_engine_tasks: set[str] = set()

    def run_blender_batch(batch_number: int, selected: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        if not selected or blender_scene_manifest is None:
            return [], []
        enriched = _overlay_storyboard_shots(
            blender_scene_manifest, selected, width=width, height=height, fps=fps
        )
        manifest_rel = Path("build/hybrid") / project_id / f"blender_manifest_batch_{batch_number:04d}.json"
        manifest_target = root / manifest_rel
        manifest_target.parent.mkdir(parents=True, exist_ok=True)
        manifest_target.write_text(json.dumps(enriched, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        batch_output = output_dir / "blender" / f"batch-{batch_number:04d}"
        batch_output.mkdir(parents=True, exist_ok=True)
        command = [
            sys.executable, str(root / "engines" / "blender_worker.py"),
            "--root", str(root), "--project-id", project_id,
            "--manifest-file", str(manifest_rel), "--output-dir",
            str(batch_output.relative_to(root)), "--shot-ids",
            ",".join(item["shot_id"] for item in selected),
            "--final-video", "--approve", "--execute",
        ]
        completed = subprocess.run(command, cwd=root, capture_output=True, text=True,
                                   timeout=timeout, check=False)
        if completed.returncode:
            raise RuntimeError("Blender final-shot worker failed: " + completed.stderr[-4000:])
        report_path = batch_output / "render_manifest.json"
        if not report_path.is_file():
            raise RuntimeError("Blender worker did not create render_manifest.json")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        return _blender_manifest_entries(root, report, selected)

    def run_threejs_batch(batch_number: int, selected: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        if not selected:
            return [], []
        enriched = _overlay_storyboard_shots(
            blender_scene_manifest, selected, width=width, height=height, fps=fps
        )
        manifest_rel = Path("build/hybrid") / project_id / f"threejs_manifest_batch_{batch_number:04d}.json"
        manifest_target = root / manifest_rel
        manifest_target.parent.mkdir(parents=True, exist_ok=True)
        manifest_target.write_text(json.dumps(enriched, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        batch_output = output_dir / "threejs" / f"batch-{batch_number:04d}"
        batch_output.mkdir(parents=True, exist_ok=True)
        command = [
            sys.executable, str(root / "engines" / "threejs_worker.py"),
            "--root", str(root), "--project-id", project_id,
            "--manifest-file", str(manifest_rel),
            "--shot-ids", ",".join(item["shot_id"] for item in selected),
            "--output-dir", str(batch_output.relative_to(root)),
            "--approve", "--execute",
        ]
        completed = subprocess.run(command, cwd=root, capture_output=True, text=True,
                                   timeout=timeout, check=False)
        if completed.returncode:
            raise RuntimeError("Three.js final-shot worker failed: " + completed.stderr[-4000:])
        report_path = batch_output / "render_manifest.json"
        if not report_path.is_file():
            raise RuntimeError("Three.js worker did not create render_manifest.json")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        return _threejs_manifest_entries(root, report, selected)

    def run_wan_batch(batch_number: int, selected: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        if not selected:
            return [], []
        batch_dir = output_dir / "wan" / f"batch-{batch_number:04d}"
        batch_dir.mkdir(parents=True, exist_ok=True)
        wan_input, wan_output = batch_dir / "shots.json", batch_dir / "video_manifest.json"
        wan_input.write_text(json.dumps({"shots": selected}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        command = [
            sys.executable, "-m", "generation.video_runner", str(wan_input),
            "--backend", backend, "--output", str(wan_output),
            "--width", str(width), "--height", str(height), "--fps", str(fps),
            "--quality-mode", quality_mode, "--server", server,
            "--timeout", str(timeout), "--poll-interval", str(poll_interval),
        ]
        if workflow_template:
            command.extend(["--workflow-template", str(workflow_template)])
        if blender_preview_manifest:
            command.extend(["--blender-preview-manifest", str(blender_preview_manifest),
                            "--blender-preview-kind", blender_preview_kind,
                            "--control-video-mode", control_video_mode])
        for flag, path in (
            ("--reference-map", reference_map), ("--shot-reference-map", shot_reference_map),
            ("--character-bibles", character_bibles), ("--environment-bibles", environment_bibles),
            ("--reference-image", reference_image),
        ):
            if path:
                command.extend([flag, str(path)])
        completed = subprocess.run(command, cwd=root, capture_output=True, text=True,
                                   timeout=timeout, check=False)
        if completed.returncode:
            raise RuntimeError("Wan shot-generation worker failed: " + completed.stderr[-4000:])
        if not wan_output.is_file():
            raise RuntimeError("Wan worker did not create its video manifest")
        manifest = json.loads(wan_output.read_text(encoding="utf-8"))
        return manifest.get("requests", []), manifest.get("results", [])

    task_by_id = {item.get("task_id"): item for item in resource_plan.get("tasks", []) if isinstance(item, dict)}
    if len(task_by_id) != len(resource_plan.get("tasks", [])):
        raise ValueError("resource plan contains malformed or duplicate task IDs")
    for batch in schedule:
        task_ids = batch.get("task_ids") if isinstance(batch, dict) else None
        if not isinstance(task_ids, list) or not task_ids:
            raise ValueError("resource schedule contains an empty or malformed batch")
        blender_ids, threejs_ids, wan_ids = [], [], []
        for task_id in task_ids:
            task = task_by_id.get(task_id)
            if task is None:
                raise ValueError(f"resource schedule references unknown task: {task_id}")
            dependencies = task.get("depends_on", [])
            if not isinstance(dependencies, list) or not set(dependencies) <= completed_task_ids:
                missing_dependencies = sorted(set(dependencies if isinstance(dependencies, list) else []) - completed_task_ids)
                raise ValueError(f"task {task_id} is not dependency-ready; missing: {missing_dependencies}")
            stage, shot_id = task.get("stage"), task.get("shot_id")
            if stage == "blender_final_shot_video":
                if shot_id not in routed_blender:
                    raise ValueError(f"schedule routes non-Blender shot to Blender: {shot_id}")
                blender_ids.append(shot_id)
                seen_engine_tasks.add(task_id)
            elif stage == "threejs_final_shot_video":
                if shot_id not in routed_threejs:
                    raise ValueError(f"schedule routes non-Three.js shot to Three.js: {shot_id}")
                threejs_ids.append(shot_id)
                seen_engine_tasks.add(task_id)
            elif stage == "video_generation":
                if shot_id not in routed_wan:
                    raise ValueError(f"schedule routes non-Wan shot to Wan: {shot_id}")
                wan_ids.append(shot_id)
                seen_engine_tasks.add(task_id)
            elif stage == "video_encode_and_qc":
                # Encoding and QC are performed by the existing localization/QC/assembly stages.
                pass
            else:
                raise ValueError(f"hybrid executor does not implement scheduled stage: {stage}")
        if any(len(ids) > 1 for ids in (blender_ids, threejs_ids, wan_ids)):
            raise ValueError("schedule batch exceeds the single-worker-per-engine concurrency limit")
        active_engines = sum(bool(ids) for ids in (blender_ids, threejs_ids, wan_ids))
        if active_engines > 1 and not parallel_isolation:
            raise ValueError("schedule attempts simultaneous 3D/GPU engines without confirmed device isolation")
        blender_selected = [shot_by_id[item] for item in blender_ids]
        threejs_selected = [shot_by_id[item] for item in threejs_ids]
        wan_selected = [shot_by_id[item] for item in wan_ids]
        futures = {}
        active = []
        if blender_selected: active.append(("blender", run_blender_batch, blender_selected))
        if threejs_selected: active.append(("threejs", run_threejs_batch, threejs_selected))
        if wan_selected: active.append(("wan", run_wan_batch, wan_selected))
        if len(active) > 1:
            with ThreadPoolExecutor(max_workers=3) as pool:
                futures = {name: pool.submit(fn, int(batch["batch"]), selected)
                           for name, fn, selected in active}
                outputs = {name: future.result() for name, future in futures.items()}
        else:
            outputs = {name: fn(int(batch["batch"]), selected) for name, fn, selected in active}
        br, bs = outputs.get("blender", ([], []))
        tr, ts = outputs.get("threejs", ([], []))
        wr, ws = outputs.get("wan", ([], []))
        completed_task_ids.update(task_ids)
        blender_requests.extend(br)
        blender_results.extend(bs)
        threejs_requests.extend(tr)
        threejs_results.extend(ts)
        wan_requests.extend(wr)
        wan_results.extend(ws)
        completed_batches.append({
            "batch": batch["batch"], "task_ids": list(task_ids),
            "blender_shot_ids": blender_ids, "threejs_shot_ids": threejs_ids,
            "wan_shot_ids": wan_ids, "executed_concurrently": len(active) > 1,
        })

    expected_tasks = ({f"blender:{item['shot_id']}" for item in blender_shots}
                      | {f"threejs:{item['shot_id']}" for item in threejs_shots}
                      | {f"video:{item['shot_id']}" for item in wan_shots})
    if seen_engine_tasks != expected_tasks:
        raise ValueError(f"execution schedule omitted engine tasks: {sorted(expected_tasks - seen_engine_tasks)}")
    requests = blender_requests + threejs_requests + wan_requests
    results = blender_results + threejs_results + wan_results
    request_ids = [item.get("job_id") for item in requests]
    result_ids = [item.get("job_id") for item in results]
    if len(request_ids) != len(set(request_ids)) or set(request_ids) != set(result_ids):
        raise RuntimeError("hybrid workers returned duplicate or mismatched request/result job IDs")
    continuity_path = output_dir / "scene_continuity_manifest.json"
    continuity_path.parent.mkdir(parents=True, exist_ok=True)
    continuity_path.write_text(json.dumps(continuity_manifest_data, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    result = {
        "schema_version": "1.2.0", "manifest_type": "hybrid_shot_video_generation",
        "project_id": project_id, "backend": "hybrid",
        "request_count": len(requests),
        "succeeded_count": sum(item.get("status") == "succeeded" for item in results),
        "simulated_count": sum(item.get("status") == "simulated" for item in results),
        "failed_count": sum(item.get("status") == "failed" for item in results),
        "requests": requests, "results": results,
        "continuity": {
            "manifest_path": str(continuity_path),
            "scene_count": continuity_manifest_data["scene_count"],
            "shot_count": continuity_manifest_data["shot_count"],
            "scene_fingerprints": {item["scene_id"]: item["continuity_fingerprint"] for item in continuity_manifest_data["scenes"]},
            "pixel_level_visual_qc_performed": False,
        },
        "execution_audit": {
            "blender_shot_ids": [item["shot_id"] for item in blender_shots],
            "threejs_shot_ids": [item["shot_id"] for item in threejs_shots],
            "wan_shot_ids": [item["shot_id"] for item in wan_shots],
            "completed_batches": completed_batches,
            "completion_order_is_not_timeline_order": True,
            "assembly_order_source": "storyboard shots array",
            "human_approval_required": requires_approval,
            "parallel_device_isolation": parallel_isolation,
            "execution_started": True,
        },
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "video_manifest.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Execute approved Blender/Three.js/Wan hybrid shot generation.")
    parser.add_argument("shots", type=Path)
    parser.add_argument("--resource-plan", type=Path, required=True)
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--blender-manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("build/hybrid"))
    parser.add_argument("--output", type=Path, help="Optional destination for the unified video manifest")
    parser.add_argument("--backend", choices=("mock", "comfyui-workflow", "svd-xt-diffusers"), default="comfyui-workflow")
    parser.add_argument("--workflow-template", type=Path)
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--width", type=int, default=832)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--quality-mode", choices=("balanced", "maximum"), default="balanced")
    parser.add_argument("--reference-map", type=Path)
    parser.add_argument("--shot-reference-map", type=Path)
    parser.add_argument("--character-bibles", type=Path)
    parser.add_argument("--environment-bibles", type=Path)
    parser.add_argument("--reference-image", type=Path)
    parser.add_argument("--blender-preview-manifest", type=Path)
    parser.add_argument("--blender-preview-kind", choices=("camera", "character"), default="camera")
    parser.add_argument("--control-video-mode", choices=("rgb", "depth", "pose", "edge"), default="rgb")
    parser.add_argument("--continuity-manifest", type=Path, help="Approved scene continuity manifest from the workflow gate")
    parser.add_argument("--timeout", type=float, default=1800)
    parser.add_argument("--poll-interval", type=float, default=2)
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    shots = json.loads(args.shots.read_text(encoding="utf-8"))
    plan = json.loads(args.resource_plan.read_text(encoding="utf-8"))
    result = execute_hybrid(
        Path.cwd(), shots, plan, project_id=args.project_id,
        blender_manifest=args.blender_manifest, output_dir=args.output_dir,
        backend=args.backend, workflow_template=args.workflow_template,
        server=args.server, width=args.width, height=args.height, fps=args.fps,
        quality_mode=args.quality_mode, reference_map=args.reference_map,
        shot_reference_map=args.shot_reference_map, character_bibles=args.character_bibles,
        environment_bibles=args.environment_bibles, reference_image=args.reference_image,
        blender_preview_manifest=args.blender_preview_manifest,
        blender_preview_kind=args.blender_preview_kind, control_video_mode=args.control_video_mode,
        continuity_manifest=args.continuity_manifest, timeout=args.timeout, poll_interval=args.poll_interval,
        approved=args.approve, execute=args.execute,
    )
    if args.output:
        destination = args.output if args.output.is_absolute() else Path.cwd() / args.output
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Hybrid generation complete: {result['succeeded_count']}/{result['request_count']} clips succeeded.")


if __name__ == "__main__":
    main()
