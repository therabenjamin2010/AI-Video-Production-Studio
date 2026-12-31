"""Approved per-shot hybrid execution: native Blender final clips + Wan AI clips."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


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
            if key in {"camera", "continuity", "generation", "production_requirements"} and isinstance(value, dict):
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
    timeout: float = 1800,
    poll_interval: float = 2,
    approved: bool = False,
    execute: bool = False,
) -> dict[str, Any]:
    """Run only after the workflow's human video-generation approval gate."""
     root = root.resolve()
    output_dir = output_dir.resolve()
    if not output_dir.is_relative_to(root):
        raise ValueError("hybrid output directory must be inside the project root")
    shots = _shot_list(shots_document)
    blender_shots, wan_shots = partition_shots(shots_document, resource_plan)
    requires_approval = bool(blender_shots) or (bool(wan_shots) and backend != "mock")
    if requires_approval and (approved is not True or execute is not True):
        raise ValueError("real hybrid execution requires approved=true and execute=true after the workflow human-approval gate")
    blender_requests, blender_results = [], []
    if blender_shots:
        manifest_path = blender_manifest if blender_manifest.is_absolute() else root / blender_manifest
        manifest_path = manifest_path.resolve()
        if not manifest_path.is_relative_to(root) or not manifest_path.is_file():
            raise FileNotFoundError("Blender-routed shots require a project-local 3D scene manifest")
        scene_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if scene_manifest.get("project_id") != project_id:
            raise ValueError("Blender scene manifest project_id does not match")
        enriched = _overlay_storyboard_shots(scene_manifest, blender_shots, width=width, height=height, fps=fps)
        manifest_rel = Path("build/hybrid") / project_id / "blender_final_shots_manifest.json"
        manifest_target = root / manifest_rel
        manifest_target.parent.mkdir(parents=True, exist_ok=True)
        manifest_target.write_text(json.dumps(enriched, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        blender_output = output_dir / "blender"
        blender_output.mkdir(parents=True, exist_ok=True)
        command = [
            sys.executable, str(root / "engines" / "blender_worker.py"),
            "--root", str(root), "--project-id", project_id,
            "--manifest-file", str(manifest_rel), "--output-dir",
            str(blender_output.relative_to(root)), "--shot-ids",
            ",".join(item["shot_id"] for item in blender_shots),
            "--final-video", "--approve", "--execute",
        ]
        completed = subprocess.run(command, cwd=root, capture_output=True, text=True,
                                   timeout=timeout, check=False)
        if completed.returncode:
            raise RuntimeError("Blender final-shot worker failed: " + completed.stderr[-4000:])
        report_path = blender_output / "render_manifest.json"
        if not report_path.is_file():
            raise RuntimeError("Blender worker did not create render_manifest.json")
        blender_report = json.loads(report_path.read_text(encoding="utf-8"))
        blender_requests, blender_results = _blender_manifest_entries(root, blender_report, blender_shots)

    wan_manifest: dict[str, Any] = {"requests": [], "results": [], "backend": backend}
    if wan_shots:
        if backend == "comfyui-workflow" and (workflow_template is None or not workflow_template.is_file()):
            raise FileNotFoundError("Wan-routed shots require a readable ComfyUI workflow template")
        wan_input = output_dir / "wan_shots.json"
        wan_output = output_dir / "wan_manifest.json"
        wan_input.write_text(json.dumps({"shots": wan_shots}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        command = [
            sys.executable, "-m", "generation.video_runner", str(wan_input),
            "--backend", backend, "--output", str(wan_output),
            "--width", str(width), "--height", str(height), "--fps", str(fps),
            "--quality-mode", quality_mode, "--server", server,
            "--timeout", str(timeout), "--poll-interval", str(poll_interval),
        ]
        if workflow_template:
            command.extend(["--workflow-template", str(workflow_template)])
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
        wan_manifest = json.loads(wan_output.read_text(encoding="utf-8"))

    requests = blender_requests + wan_manifest.get("requests", [])
    results = blender_results + wan_manifest.get("results", [])
    result = {
        "schema_version": "1.1.0", "manifest_type": "hybrid_shot_video_generation",
        "project_id": project_id, "backend": "hybrid",
        "request_count": len(requests),
        "succeeded_count": sum(item.get("status") == "succeeded" for item in results),
        "simulated_count": sum(item.get("status") == "simulated" for item in results),
        "failed_count": sum(item.get("status") == "failed" for item in results),
        "requests": requests, "results": results,
        "execution_audit": {
            "blender_shot_ids": [item["shot_id"] for item in blender_shots],
            "wan_shot_ids": [item["shot_id"] for item in wan_shots],
            "completion_order_is_not_timeline_order": True,
            "assembly_order_source": "storyboard shots array",
            "human_approval_required": True,
            "execution_started": True,
        },
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "video_manifest.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Execute approved Blender/Wan hybrid shot generation.")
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
        timeout=args.timeout, poll_interval=args.poll_interval,
        approved=args.approve, execute=args.execute,
    )
    if args.output:
        destination = args.output if args.output.is_absolute() else Path.cwd() / args.output
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    print(f"Hybrid generation complete: {result['succeeded_count']}/{result['request_count']} clips succeeded.")


if __name__ == "__main__":
    main()
