"""Conservative, inspection-only readiness assessment for local ComfyUI video workflows."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from production.comfyui_validator import validate_comfyui_workflow
from production.comfyui_model_matcher import match_workflow_models
from production.hardware_workflow_advisor import recommend_workflow_settings
from production.ipadapter_workflow_gate import assess_ipadapter_candidate
from production.smoke_tests import _optional_comfy_node_info

IPADAPTER_CANDIDATE_PATH = "workflows/ipadapter_multireference_still_api.json"
IPADAPTER_REVIEW_PATH = "build/ipadapter_compatibility_review.json"

RUNTIME_INSPECTION_PATH = "build/runtime-inspection/comfyui-runtime-report.json"
RUNTIME_INSPECTION_MAX_AGE_SECONDS = 1800


def _load_saved_runtime_inspection(root: Path, server: str) -> dict[str, Any]:
    """Load only a recent, successful report for the exact configured ComfyUI endpoint."""
    path = root / RUNTIME_INSPECTION_PATH
    if not path.is_file():
        return {"status": "not_found", "reason": "Run Inspect and save report in the Studio dashboard first."}
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"status": "invalid", "reason": f"Saved runtime report is unreadable: {exc}"}
    if not isinstance(report, dict):
        return {"status": "invalid", "reason": "Saved runtime report must be a JSON object."}
    if report.get("runtime_verified") is not True or report.get("status") != "connected":
        return {"status": "unverified", "reason": "The saved inspection did not verify a connected ComfyUI runtime."}
    if report.get("server") != server:
        return {"status": "wrong_server", "reason": "The saved report belongs to a different ComfyUI endpoint. Inspect and save the currently configured endpoint."}
    try:
        inspected_at = datetime.fromisoformat(str(report.get("inspected_at", "")).replace("Z", "+00:00"))
        if inspected_at.tzinfo is None:
            raise ValueError("timestamp has no timezone")
        age = (datetime.now(timezone.utc) - inspected_at.astimezone(timezone.utc)).total_seconds()
    except (TypeError, ValueError):
        return {"status": "invalid_timestamp", "reason": "Saved report has no valid timezone-aware inspection timestamp."}
    if age < -60 or age > RUNTIME_INSPECTION_MAX_AGE_SECONDS:
        return {"status": "stale", "reason": "Saved inspection is older than 30 minutes or has a future timestamp. Inspect and save again."}
    conditioning = report.get("reference_conditioning")
    if not isinstance(conditioning, dict):
        return {"status": "incomplete", "reason": "Saved report does not contain reference-conditioning evidence."}
    ipadapter = conditioning.get("ipadapter")
    if not isinstance(ipadapter, dict) or not isinstance(ipadapter.get("model_inventory"), dict):
        return {"status": "incomplete", "reason": "Saved report does not contain IPAdapter node and structured model inventory evidence."}
    return {"status": "fresh", "report": report, "age_seconds": max(0, int(age))}


def _template_identity(root: Path, workflow_template_path: str) -> tuple[Path, str]:
    supplied = Path(workflow_template_path)
    if supplied.is_absolute():
        raise ValueError("workflow template path must be project-relative")
    path = (root / supplied).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("workflow template must be an existing file inside the project")
    if path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("workflow template exceeds the 2 MB safety limit")
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def _latest_video_smoke(root: Path, workflow_template_path: str,
                        template_sha256: str) -> dict[str, Any]:
    folder = root / "build/smoke-tests"
    if not folder.is_dir():
        return {"status": "not_tested", "reason": "No video smoke-test reports exist yet."}
    matches: list[tuple[str, dict[str, Any]]] = []
    stale = False
    for report_path in folder.glob("comfyui-video-*.json"):
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(report, dict) or report.get("engine") != "comfyui-video":
            continue
        report_template = report.get("workflow_template_path", report.get("workflow_template"))
        if report_template != workflow_template_path:
            continue
        if not report.get("workflow_template_sha256") or report.get("workflow_template_sha256") != template_sha256:
            stale = True
            continue
        matches.append((str(report.get("completed_at", "")), report))
    if not matches:
        reason = ("A prior report exists, but it cannot be proven to match the current template revision."
                  if stale else "No smoke test has been run for this exact workflow template revision.")
        return {"status": "not_tested", "reason": reason, "stale_or_unattributed_report_found": stale}
    matches.sort(key=lambda item: item[0])
    report = matches[-1][1]
    return {
        "status": report.get("status", "unknown"), "model_path": report.get("model_path"),
        "output_path": report.get("output_path"), "completed_at": report.get("completed_at"),
        "workflow_template_sha256": report.get("workflow_template_sha256"),
        "runtime_verified": bool(report.get("runtime_verified")),
        "reason": "Latest report matching the exact workflow path and SHA-256 revision.",
    }


def _ipadapter_multireference_readiness(root: Path, server: str, runtime_report: dict[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate an explicitly configured candidate; never synthesize or submit one."""
    workflow_path = root / IPADAPTER_CANDIDATE_PATH
    review_path = root / IPADAPTER_REVIEW_PATH
    if not workflow_path.is_file() or not review_path.is_file():
        return {
            "status": "not_configured",
            "workflow_path": IPADAPTER_CANDIDATE_PATH,
            "compatibility_review_path": IPADAPTER_REVIEW_PATH,
            "blockers": ["A candidate API workflow and its operator-reviewed compatibility record are both required."],
            "generation_started": False,
            "workflow_submitted": False,
        }
    if workflow_path.stat().st_size > 2 * 1024 * 1024 or review_path.stat().st_size > 256 * 1024:
        return {"status": "blocked", "blockers": ["Candidate workflow or compatibility review exceeds its safety limit."],
                "generation_started": False, "workflow_submitted": False}
    try:
        workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
        review = json.loads(review_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"status": "blocked", "blockers": [f"Candidate configuration is invalid JSON: {exc}"],
                "generation_started": False, "workflow_submitted": False}
    if not isinstance(workflow, dict) or not isinstance(review, dict):
        return {"status": "blocked", "blockers": ["Candidate workflow and compatibility review must be JSON objects."],
                "generation_started": False, "workflow_submitted": False}
    if runtime_report is None:
        saved = _load_saved_runtime_inspection(root, server)
        if saved.get("status") != "fresh":
            return {"status": "blocked", "blockers": [saved.get("reason", "A fresh saved runtime inspection is required.")],
                    "generation_started": False, "workflow_submitted": False}
        runtime_report = saved["report"]
    node_names = {"IPAdapterUnifiedLoader", "IPAdapterAdvanced", "LoadImage", "ImageBatch", "CheckpointLoaderSimple"}
    node_names.update(
        node.get("class_type")
        for node in workflow.values()
        if isinstance(node, dict) and isinstance(node.get("class_type"), str)
    )
    node_info = {name: _optional_comfy_node_info(server, name) for name in sorted(node_names)}
    inventory = runtime_report["reference_conditioning"]["ipadapter"].get("model_inventory", {})
    result = assess_ipadapter_candidate(workflow, node_info, inventory, review)
    result["runtime_inspection"] = {"status": "fresh_saved_report", "report_path": RUNTIME_INSPECTION_PATH}
    return result


def _saved_reference_conditioning(root: Path, server: str) -> dict[str, Any]:
    saved = _load_saved_runtime_inspection(root, server)
    if saved.get("status") != "fresh":
        return {"status": "unavailable", "inspection_status": saved.get("status"),
                "reason": saved.get("reason"), "report_path": RUNTIME_INSPECTION_PATH}
    report = saved["report"]
    return {"status": "inspected", **report["reference_conditioning"],
            "inspection_status": "fresh_saved_report", "report_path": RUNTIME_INSPECTION_PATH,
            "age_seconds": saved["age_seconds"]}

def assess_pre_generation_readiness(root: str | Path, workflow_template_path: str,
                                    server: str = "http://127.0.0.1:8188") -> dict[str, Any]:
    """Combine dependency, selector, hardware and exact-revision smoke-test evidence.

    This function never submits a generation job or modifies the workflow.
    """
    project = Path(root).resolve()
    template_path, template_sha256 = _template_identity(project, workflow_template_path)
    stages: dict[str, Any] = {}
    errors: list[str] = []
    for key, operation in (
        ("workflow_validation", lambda: validate_comfyui_workflow(project, workflow_template_path, server)),
        ("model_matching", lambda: match_workflow_models(project, workflow_template_path, server)),
        ("hardware_advice", lambda: recommend_workflow_settings(project, workflow_template_path)),
        ("reference_conditioning", lambda: _saved_reference_conditioning(project, server)),
        ("ipadapter_multireference", lambda: _ipadapter_multireference_readiness(project, server)),
    ):
        try:
            stages[key] = operation()
        except (ValueError, OSError, RuntimeError, json.JSONDecodeError) as exc:
            stages[key] = {"status": "unavailable", "error": str(exc)}
            errors.append(f"{key}: {exc}")

    smoke = _latest_video_smoke(project, workflow_template_path, template_sha256)
    stages["video_smoke_test"] = smoke
    validation = stages["workflow_validation"].get("status")
    matching = stages["model_matching"].get("status")
    hardware = stages["hardware_advice"].get("status")
    smoke_status = smoke.get("status")
    reference_status = stages["reference_conditioning"].get("status")
    ipadapter_candidate_status = stages["ipadapter_multireference"].get("status")
    blockers: list[str] = []
    next_actions: list[str] = []
    if validation in {"failed", "unavailable"}:
        blockers.append("Workflow validation failed or could not be completed.")
        next_actions.append("Resolve ComfyUI node, input and binding errors, then rerun validation.")
    elif validation == "review":
        next_actions.append("Review model-choice warnings reported by workflow validation.")
    if matching in {"missing_model", "missing_nodes", "unavailable"}:
        blockers.append("One or more workflow model selectors or required nodes are missing.")
        next_actions.append("Install or select the exact required model/node dependencies, rescan, and rerun matching.")
    elif matching != "compatible":
        next_actions.append("Resolve model selector evidence gaps and rerun exact model matching.")
    if hardware == "high_memory_risk":
        blockers.append("The hardware advisor detected a high system-memory risk.")
        next_actions.append("Reduce the workload or use a machine with more memory before attempting inference.")
    elif hardware != "measured_gpu_heuristic":
        next_actions.append("Treat hardware capacity as uncertain; inspect available GPU/runtime and monitor memory during a smoke test.")
    if reference_status != "inspected":
        next_actions.append("Reference-conditioning capability inspection is unavailable; do not assume multi-reference support.")
    else:
        wan_reference = stages["reference_conditioning"].get("wan22_i2v", {})
        ipadapter_reference = stages["reference_conditioning"].get("ipadapter", {})
        if wan_reference.get("supports_multiple_reference_images") is not True:
            next_actions.append("Wan 2.2 I2V is single-start-image only; use a reviewed shot keyframe or a separately validated multi-reference-compatible image workflow.")
        ipadapter_status = ipadapter_reference.get("status", "")
        if ipadapter_status == "nodes_detected_model_inventory_incomplete":
            next_actions.append("IPAdapter nodes are present, but one or more model-folder listings are unavailable; inspect ComfyUI model paths before deciding whether a workflow can run.")
        elif ipadapter_status == "nodes_detected_required_model_files_missing":
            next_actions.append("IPAdapter nodes are present, but the read-only inventory found no candidate file in at least one required folder; do not enable the path yet.")
        elif ipadapter_status == "candidate_files_detected_compatibility_unverified":
            next_actions.append("Candidate model files are listed, but exact checkpoint/adapter/CLIP Vision pairing and multi-image semantics remain unverified.")
        elif ipadapter_status == "nodes_detected_model_and_weight_compatibility_unverified":
            next_actions.append("IPAdapter nodes are present, but model inventory was not supplied; verify compatibility before enabling multi-reference.")
    if ipadapter_candidate_status == "not_configured":
        next_actions.append("Multi-reference still-image generation remains disabled until a candidate API graph and operator-reviewed compatibility record are supplied.")
    elif ipadapter_candidate_status == "blocked":
        next_actions.append("Resolve the IPAdapter candidate graph, installed schema, model inventory and explicit compatibility-review blockers.")
    elif ipadapter_candidate_status == "eligible_for_manual_smoke_test":
        next_actions.append("Candidate is eligible only for a bounded manual still-image smoke test; review the output before enabling it.")
    elif ipadapter_candidate_status == "unavailable":
        next_actions.append("IPAdapter candidate readiness could not be inspected; keep multi-reference generation disabled.")
    if smoke_status in {"failed", "error"}:
        blockers.append("The latest matching video inference smoke test failed.")
        next_actions.append("Inspect the smoke-test error and correct the workflow/runtime before retrying.")
    elif smoke_status != "smoke_test_passed":
        next_actions.append("Run the explicit short video smoke test and review the generated clip.")
    if blockers:
        status = "blocked"
    elif smoke_status == "smoke_test_passed" and validation == "passed" and matching == "compatible" and hardware != "high_memory_risk":
        status = "smoke_test_passed"
    elif validation == "passed" and matching == "compatible" and hardware == "measured_gpu_heuristic":
        status = "ready_for_smoke_test"
    else:
        status = "review_required"
    if not next_actions and status == "smoke_test_passed":
        next_actions.append("Review the clip's visual quality and motion manually; this gate does not approve production use.")
    return {
        "status": status, "workflow_template_path": workflow_template_path,
        "workflow_template_sha256": template_sha256,
        "assessed_at": datetime.now(timezone.utc).isoformat(), "stages": stages,
        "blockers": blockers, "next_actions": list(dict.fromkeys(next_actions)),
        "summary": {
            "workflow_validation": validation or "unavailable", "model_matching": matching or "unavailable",
            "hardware_advice": hardware or "unavailable", "reference_conditioning": reference_status or "unavailable",
            "ipadapter_multireference": ipadapter_candidate_status or "unavailable",
            "video_smoke_test": smoke_status or "not_tested",
        },
        "runtime_verified": smoke_status == "smoke_test_passed",
        "workflow_modified": False, "generation_started": False,
        "limitations": [
            "This is a pre-generation evidence gate, not production approval or a quality assessment.",
            "A passing smoke test confirms a video stream but does not prove visual quality, temporal consistency, audio or production stability.",
            "Reference-node discovery is structural only. IPAdapter presence does not prove checkpoint or Wan compatibility.",
            "Multi-reference eligibility is separate from Wan 2.2 I2V, which remains single-start-image only.",
            "Hardware advice is heuristic and only detects NVIDIA VRAM through the saved inventory.",
            "Only smoke-test reports carrying the exact current workflow-template SHA-256 are eligible.",
        ],
    }
