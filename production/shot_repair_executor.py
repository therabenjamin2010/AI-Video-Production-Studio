"""Fingerprint-gated, shot-scoped repair execution.

This is an explicit operator action, not a workflow auto-stage. It delegates
only approved shots to the existing hybrid workers and writes a new versioned
manifest; the source manifest and original clips are never overwritten.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from production.hybrid_executor import execute_hybrid
from production.resource_planner import _build_execution_schedule


def _read(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected a JSON object in {path}")
    return value


def _inside(root: Path, path: Path, label: str) -> Path:
    resolved = path if path.is_absolute() else root / path
    resolved = resolved.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"{label} must remain inside the project root")
    return resolved


def _approved_shots(plan: dict[str, Any], approval: dict[str, Any]) -> list[dict[str, Any]]:
    if approval.get("approved") is not True:
        raise ValueError("repair approval must contain approved=true")
    fingerprint = plan.get("repair_plan_fingerprint")
    if not isinstance(fingerprint, str) or approval.get("repair_plan_fingerprint") != fingerprint:
        raise ValueError("approval fingerprint does not match the current repair plan")
    requested = approval.get("approved_shot_ids")
    if not isinstance(requested, list) or not requested or any(not isinstance(x, str) or not x for x in requested):
        raise ValueError("approval must list non-empty approved_shot_ids")
    if len(requested) != len(set(requested)):
        raise ValueError("approval contains duplicate shot IDs")
    by_id = {item.get("shot_id"): item for item in plan.get("shots", []) if isinstance(item, dict)}
    if len(by_id) != len(plan.get("shots", [])):
        raise ValueError("repair plan contains malformed or duplicate shot entries")
    selected = []
    for shot_id in requested:
        item = by_id.get(shot_id)
        if item is None:
            raise ValueError(f"shot {shot_id} is not present in the repair plan")
        if item.get("status") != "awaiting_human_approval" or item.get("execution_authorized") is not False:
            raise ValueError(f"shot {shot_id} is not eligible for approval")
        if item.get("blocked_reasons"):
            raise ValueError(f"shot {shot_id} has unresolved blockers")
        if item.get("preserve_original") is not True or item.get("regenerate_neighbors") is not False:
            raise ValueError(f"shot {shot_id} violates the preservation policy")
        selected.append(item)
    return selected


def _filtered_resource_plan(resource_plan: dict[str, Any], selected_ids: set[str]) -> dict[str, Any]:
    decisions = resource_plan.get("route_decisions")
    tasks = resource_plan.get("tasks")
    if not isinstance(decisions, list) or not isinstance(tasks, list):
        raise ValueError("resource plan must contain route_decisions and tasks arrays")
    selected_decisions = [x for x in decisions if isinstance(x, dict) and x.get("shot_id") in selected_ids]
    if {x.get("shot_id") for x in selected_decisions} != selected_ids:
        raise ValueError("resource plan does not contain an engine route for every approved shot")
    selected_tasks = [x for x in tasks if isinstance(x, dict) and x.get("shot_id") in selected_ids]
    if not selected_tasks:
        raise ValueError("resource plan contains no executable tasks for the approved shots")
    task_ids = {x.get("task_id") for x in selected_tasks}
    if None in task_ids or len(task_ids) != len(selected_tasks):
        raise ValueError("resource plan contains malformed or duplicate selected task IDs")
    for task in selected_tasks:
        dependencies = task.get("depends_on", [])
        if not isinstance(dependencies, list) or not set(dependencies) <= task_ids:
            raise ValueError(f"selected task {task.get('task_id')} depends on a task outside the approved shot set")
    filtered = dict(resource_plan)
    filtered["route_decisions"] = selected_decisions
    filtered["tasks"] = selected_tasks
    filtered["execution_schedule"] = _build_execution_schedule(
        selected_tasks, parallel_device_isolation=resource_plan.get("parallel_device_isolation") is True
    )
    filtered["shot_count"] = len(selected_ids)
    filtered["execution_started"] = False
    return filtered


def execute_approved_repairs(
    root: Path, *, plan_path: Path, approval_path: Path, storyboard_path: Path,
    resource_plan_path: Path, source_manifest_path: Path, blender_manifest_path: Path | None,
    output_dir: Path, replacement_manifest_path: Path, repair_history_path: Path = Path("build/shot_repair_history.json"),
    backend: str = "comfyui-workflow",
    workflow_template: Path | None = None, server: str = "http://127.0.0.1:8188",
    width: int = 832, height: int = 480, fps: int = 24,
    quality_mode: str = "balanced", reference_map: Path | None = None,
    shot_reference_map: Path | None = None, character_bibles: Path | None = None,
    environment_bibles: Path | None = None, reference_image: Path | None = None,
    timeout: float = 1800,
    poll_interval: float = 2,
) -> dict[str, Any]:
    """Execute only the explicitly approved shots and publish a new manifest version."""
    root = root.resolve()
    plan_file = _inside(root, plan_path, "repair plan")
    approval_file = _inside(root, approval_path, "approval file")
    storyboard_file = _inside(root, storyboard_path, "storyboard")
    resource_file = _inside(root, resource_plan_path, "resource plan")
    source_file = _inside(root, source_manifest_path, "source video manifest")
    output_target = _inside(root, output_dir, "repair output directory")
    replacement_file = _inside(root, replacement_manifest_path, "replacement manifest")
    if not plan_file.is_file() or not approval_file.is_file() or not storyboard_file.is_file():
        raise FileNotFoundError("repair plan, approval, and storyboard must exist")
    if not resource_file.is_file() or not source_file.is_file():
        raise FileNotFoundError("resource plan and source video manifest must exist")
    if output_target.exists() and (not output_target.is_dir() or any(output_target.iterdir())):
        raise FileExistsError("repair output directory must be new or empty; existing versions are never overwritten")
    if replacement_file.exists():
        raise FileExistsError("replacement manifest already exists; choose a new versioned destination")
    plan, approval = _read(plan_file), _read(approval_file)
    selected = _approved_shots(plan, approval)
    selected_ids = {x["shot_id"] for x in selected}
    shots_doc = json.loads(storyboard_file.read_text(encoding="utf-8"))
    shots = shots_doc.get("shots") if isinstance(shots_doc, dict) else shots_doc
    if not isinstance(shots, list):
        raise ValueError("storyboard must contain a shots array")
    shot_by_id = {x.get("shot_id"): x for x in shots if isinstance(x, dict)}
    if len(shot_by_id) != len(shots) or not selected_ids <= set(shot_by_id):
        raise ValueError("storyboard is missing or duplicates an approved shot")
    selected_shots = [shot for shot in shots if shot.get("shot_id") in selected_ids]
    source = _read(source_file)
    requests, results = source.get("requests"), source.get("results")
    if not isinstance(requests, list) or not isinstance(results, list):
        raise ValueError("source video manifest must contain requests and results arrays")
    req_by_shot = {x.get("shot_id"): x for x in requests if isinstance(x, dict)}
    res_by_job = {str(x.get("job_id")): x for x in results if isinstance(x, dict) and x.get("job_id")}
    if not selected_ids <= set(req_by_shot):
        raise ValueError("source manifest is missing an original request for an approved shot")
    for item in selected:
        original = req_by_shot[item["shot_id"]]
        if str(original.get("job_id")) != str(item.get("source_job_id")):
            raise ValueError(f"source job ID changed for {item['shot_id']}; regenerate and re-approve the plan")
        if original.get("output_uri") == "":
            raise ValueError(f"invalid original output URI for {item['shot_id']}")
        if str(original.get("engine") or original.get("backend")) != str(item.get("engine")):
            raise ValueError(f"engine assignment changed for {item['shot_id']}; regenerate and re-approve the plan")
        previous_result = res_by_job.get(str(item.get("source_job_id")))
        previous_uri = previous_result.get("output_uri") if previous_result else None
        if previous_uri != item.get("original_output_uri"):
            raise ValueError(f"original clip changed for {item['shot_id']}; regenerate and re-approve the plan")
    history_file = _inside(root, repair_history_path, "repair history")
    history = _read(history_file) if history_file.is_file() else {"schema_version": "1.0.0", "attempts": {}}
    attempts = history.get("attempts", {})
    if not isinstance(attempts, dict):
        raise ValueError("repair history attempts must be an object")
    updated_attempts = dict(attempts)
    for item in selected:
        shot_id = item["shot_id"]
        count = updated_attempts.get(shot_id, 0)
        if isinstance(count, dict):
            count = count.get("count", 0)
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(f"repair history count for {shot_id} is invalid")
        if count >= int(item.get("max_attempts", plan.get("max_attempts", 2))):
            raise ValueError(f"repair attempt limit reached for {shot_id}")
        if item.get("attempt_number") != count + 1:
            raise ValueError(f"repair plan for {shot_id} is stale; regenerate it from the latest repair history")
        updated_attempts[shot_id] = count + 1
    resource = _filtered_resource_plan(_read(resource_file), selected_ids)
    route_by_id = {x["shot_id"]: x["execution_engine"] for x in resource["route_decisions"]}
    for item in selected:
        if route_by_id[item["shot_id"]] != item.get("engine"):
            raise ValueError(f"resource plan route differs from approved engine for {item['shot_id']}")
    blender_file = None
    if blender_manifest_path is not None:
        blender_file = _inside(root, blender_manifest_path, "3D scene manifest")
    if any(route_by_id[x] in {"blender", "threejs"} for x in selected_ids):
        if blender_file is None or not blender_file.is_file():
            raise FileNotFoundError("approved Blender/Three.js shots require the shared project 3D scene manifest")
    def optional_path(path: Path | None, label: str) -> Path | None:
        return _inside(root, path, label) if path else None
    # Count the attempt before launching a worker so failed renders cannot bypass retry limits.
    history_file.parent.mkdir(parents=True, exist_ok=True)
    history.update({"schema_version": "1.0.0", "attempts": updated_attempts})
    temporary_history = history_file.with_name(history_file.name + ".tmp")
    temporary_history.write_text(json.dumps(history, indent=2, ensure_ascii=False) + chr(10), encoding="utf-8")
    os.replace(temporary_history, history_file)
    generated = execute_hybrid(
        root, {"shots": selected_shots}, resource, project_id=str(plan.get("project_id") or source.get("project_id") or ""),
        blender_manifest=blender_file or root / "build" / "unused-3d-manifest.json",
        output_dir=output_target, backend=backend,
        workflow_template=optional_path(workflow_template, "workflow template"),
        server=server, width=width, height=height, fps=fps, quality_mode=quality_mode,
        reference_map=optional_path(reference_map, "reference map"),
        shot_reference_map=optional_path(shot_reference_map, "shot reference map"),
        character_bibles=optional_path(character_bibles, "character bibles"),
        environment_bibles=optional_path(environment_bibles, "environment bibles"),
        reference_image=optional_path(reference_image, "reference image"),
        continuity_manifest=None, timeout=timeout, poll_interval=poll_interval,
        approved=True, execute=True,
    )
    generated_requests, generated_results = generated.get("requests", []), generated.get("results", [])
    if {x.get("shot_id") for x in generated_requests} != selected_ids:
        raise RuntimeError("repair workers did not return exactly the approved shot set")
    if any(x.get("status") != "succeeded" for x in generated_results):
        raise RuntimeError("one or more repair renders failed; source manifest remains unchanged")
    replacement_by_job = {str(x.get("job_id")): x for x in generated_results}
    generated_request_by_shot = {x.get("shot_id"): x for x in generated_requests}
    merged_requests = [
        generated_request_by_shot.get(x.get("shot_id"), x) if x.get("shot_id") in selected_ids else x
        for x in requests
    ]
    merged_results = []
    replaced_versions = list(source.get("replaced_versions", []))
    for request in requests:
        if request.get("shot_id") in selected_ids:
            old_job = str(request.get("job_id"))
            old_result = res_by_job.get(old_job)
            replaced_versions.append({
                "shot_id": request.get("shot_id"), "job_id": old_job,
                "request": request, "result": old_result,
                "retained_original": True,
            })
    for request in merged_requests:
        if request.get("shot_id") in selected_ids:
            job = str(request.get("job_id"))
            result = replacement_by_job.get(job)
            if result is None:
                result = next((x for x in generated_results if x.get("shot_id") == request.get("shot_id")), None)
            if result is None:
                raise RuntimeError(f"replacement result missing for {request.get('shot_id')}")
            merged_results.append(result)
        else:
            old = res_by_job.get(str(request.get("job_id")))
            if old is None:
                raise RuntimeError(f"source result missing for untouched shot {request.get('shot_id')}")
            merged_results.append(old)
    output = dict(source)
    output.update({
        "schema_version": "1.0.0", "manifest_type": "shot_repair_version",
        "project_id": plan.get("project_id") or source.get("project_id"),
        "source_manifest": str(source_file.relative_to(root)),
        "repair_plan_fingerprint": plan["repair_plan_fingerprint"],
        "approved_shot_ids": sorted(selected_ids),
        "requests": merged_requests, "results": merged_results,
        "request_count": len(merged_requests),
        "succeeded_count": sum(x.get("status") == "succeeded" for x in merged_results),
        "failed_count": sum(x.get("status") == "failed" for x in merged_results),
        "replaced_versions": replaced_versions,
        "repair_execution": {"execution_started": True, "human_approval_verified": True,
                             "neighbor_shots_regenerated": False, "original_manifest_modified": False},
    })
    replacement_file.parent.mkdir(parents=True, exist_ok=True)
    replacement_file.write_text(json.dumps(output, indent=2, ensure_ascii=False) + chr(10), encoding="utf-8")
    return {"replacement_manifest": str(replacement_file), "approved_shot_ids": sorted(selected_ids),
            "neighbor_shots_regenerated": False, "original_manifest_modified": False,
            "generated_count": len(generated_results), "retained_original_count": len(selected_ids)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Execute only fingerprint-approved shot repairs.")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--approval", type=Path, required=True)
    parser.add_argument("--storyboard", type=Path, required=True)
    parser.add_argument("--resource-plan", type=Path, required=True)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--blender-manifest", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--replacement-manifest", type=Path, required=True)
    parser.add_argument("--repair-history", type=Path, default=Path("build/shot_repair_history.json"))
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
    parser.add_argument("--execute", action="store_true", help="Required explicit authorization to start render jobs.")
    args = parser.parse_args()
    if not args.execute:
        raise SystemExit("Dry-run only: pass --execute after reviewing the fingerprint-bound approval file.")
    result = execute_approved_repairs(
        args.root, plan_path=args.plan, approval_path=args.approval,
        storyboard_path=args.storyboard, resource_plan_path=args.resource_plan,
        source_manifest_path=args.source_manifest, blender_manifest_path=args.blender_manifest,
        output_dir=args.output_dir, replacement_manifest_path=args.replacement_manifest,
        repair_history_path=args.repair_history,
        backend=args.backend, workflow_template=args.workflow_template, server=args.server,
        width=args.width, height=args.height, fps=args.fps, quality_mode=args.quality_mode,
        reference_map=args.reference_map, shot_reference_map=args.shot_reference_map,
        character_bibles=args.character_bibles, environment_bibles=args.environment_bibles,
        reference_image=args.reference_image, timeout=args.timeout, poll_interval=args.poll_interval,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
