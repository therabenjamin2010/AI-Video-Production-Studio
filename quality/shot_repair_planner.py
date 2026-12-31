"""Conservative, shot-scoped repair planning from scene continuity QC.

This module never launches renderers. It emits a human-reviewable plan and keeps
original outputs intact; execution is a separate explicitly approved operation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPAIR_RULES = {
    "technical_qc_failed": ("rerun_same_shot", "technical"),
    "video_result_missing": ("rerun_same_shot", "generation"),
    "video_generation_not_successful": ("rerun_same_shot", "generation"),
    "shot_duration_mismatch": ("correct_shot_timing_and_rerun", "timing"),
    "width_mismatch": ("correct_shot_output_profile_and_rerun", "technical"),
    "height_mismatch": ("correct_shot_output_profile_and_rerun", "technical"),
    "fps_mismatch": ("correct_shot_output_profile_and_rerun", "technical"),
    "face_appearance_review": ("refresh_approved_identity_reference_and_rerun", "identity"),
    "face_appearance_failed": ("refresh_approved_identity_reference_and_rerun", "identity"),
    "wardrobe_environment_regions_review": ("refresh_approved_region_reference_and_rerun", "appearance"),
    "wardrobe_environment_regions_failed": ("refresh_approved_region_reference_and_rerun", "appearance"),
    "temporal_motion_review": ("revise_motion_or_camera_instructions_and_rerun", "motion"),
    "temporal_motion_failed": ("revise_motion_or_camera_instructions_and_rerun", "motion"),
    "semantic_reference_similarity_review": ("refresh_shot_reference_and_rerun", "reference"),
    "semantic_reference_similarity_failed": ("refresh_shot_reference_and_rerun", "reference"),
    "character_tracking_review": ("verify_character_tracking_and_rerun", "identity"),
    "character_tracking_failed": ("verify_character_tracking_and_rerun", "identity"),
    "observed_entity_continuity_review": ("correct_shot_continuity_state_and_rerun", "continuity"),
    "observed_entity_continuity_failed": ("correct_shot_continuity_state_and_rerun", "continuity"),
}

NON_REPAIRABLE = {
    "shot_request_cardinality_mismatch": "Render request mapping is ambiguous; repair the manifest before rendering.",
    "scene_id_mismatch": "Shot is assigned to the wrong scene; correct the storyboard/manifest first.",
    "technical_qc_result_missing": "No technical inspection evidence exists; inspect the clip before deciding to rerender.",
    "simulated_output_not_visually_inspected": "Mock output is not a real clip and cannot be repaired as footage.",
}


def build_shot_repair_plan(qc_report: dict[str, Any], video_manifest: dict[str, Any],
                           repair_history: dict[str, Any] | None = None,
                           *, max_attempts: int = 2) -> dict[str, Any]:
    """Create a bounded plan for only repairable affected shots; never execute jobs."""
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 5:
        raise ValueError("max_attempts must be an integer from 1 to 5")
    shots = qc_report.get("shots")
    requests, results = video_manifest.get("requests"), video_manifest.get("results")
    if not isinstance(shots, list) or not isinstance(requests, list) or not isinstance(results, list):
        raise ValueError("QC shots and video requests/results must be arrays")
    request_by_job = {str(x.get("job_id")): x for x in requests if isinstance(x, dict) and x.get("job_id")}
    result_by_job = {str(x.get("job_id")): x for x in results if isinstance(x, dict) and x.get("job_id")}
    history = (repair_history or {}).get("attempts", {})
    if not isinstance(history, dict):
        raise ValueError("repair_history.attempts must be an object")
    plans, untouched = [], []
    for shot in shots:
        if not isinstance(shot, dict) or not shot.get("shot_id"):
            raise ValueError("each QC shot requires shot_id")
        shot_id = str(shot["shot_id"])
        issues = shot.get("issues", [])
        if not isinstance(issues, list):
            raise ValueError(f"issues for {shot_id} must be an array")
        repairable, blocked_reasons = [], []
        for issue in issues:
            if not isinstance(issue, dict):
                continue
            code = str(issue.get("code", ""))
            if code in REPAIR_RULES:
                action, category = REPAIR_RULES[code]
                repairable.append({"issue_code": code, "action": action, "category": category})
            elif code in NON_REPAIRABLE:
                blocked_reasons.append({"issue_code": code, "reason": NON_REPAIRABLE[code]})
        if not repairable and not blocked_reasons:
            untouched.append(shot_id)
            continue
        job_id = str(shot.get("asset_id") or "")
        request = request_by_job.get(job_id)
        result = result_by_job.get(job_id)
        if not request:
            blocked_reasons.append({"issue_code": "render_request_unavailable",
                                   "reason": "Cannot safely target a rerun without the original job request."})
        if not result or not result.get("output_uri"):
            original_output = None
        else:
            original_output = result["output_uri"]
        attempts = history.get(shot_id, 0)
        if isinstance(attempts, dict):
            attempts = attempts.get("count", 0)
        if not isinstance(attempts, int) or attempts < 0:
            raise ValueError(f"repair attempt count for {shot_id} must be a non-negative integer")
        if attempts >= max_attempts:
            blocked_reasons.append({"issue_code": "repair_attempt_limit_reached",
                                   "reason": f"Shot has reached the {max_attempts}-attempt repair limit."})
        engine = shot.get("engine") or (request or {}).get("engine")
        plans.append({
            "shot_id": shot_id, "scene_id": shot.get("scene_id"),
            "source_job_id": job_id or None, "engine": engine,
            "original_output_uri": original_output,
            "attempt_number": attempts + 1, "max_attempts": max_attempts,
            "actions": repairable, "blocked_reasons": blocked_reasons,
            "status": "not_repairable" if blocked_reasons else "awaiting_human_approval",
            "preserve_original": True, "regenerate_neighbors": False,
            "execution_authorized": False,
        })
    canonical = {"qc_decision": qc_report.get("decision"), "plans": plans,
                 "untouched_shot_ids": untouched, "max_attempts": max_attempts}
    fingerprint = hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {
        "schema_version": "1.0.0", "plan_type": "shot_scoped_repair_plan",
        "project_id": qc_report.get("project_id"), "qc_decision": qc_report.get("decision"),
        "decision": "repair_required" if any(x["status"] == "awaiting_human_approval" for x in plans)
                    else ("manual_intervention" if plans else "no_repair_required"),
        "execution_authorized": False, "human_approval_required": True,
        "max_attempts": max_attempts, "repair_plan_fingerprint": fingerprint,
        "summary": {"affected_shot_count": len(plans),
                    "repairable_shot_count": sum(x["status"] == "awaiting_human_approval" for x in plans),
                    "manual_intervention_count": sum(x["status"] == "not_repairable" for x in plans),
                    "untouched_shot_count": len(untouched)},
        "shots": plans, "untouched_shot_ids": untouched,
        "policy": ["Only shots with explicit repairable QC findings are included.",
                   "Neighboring shots are never regenerated by this planner.",
                   "Original outputs are retained; replacements must be versioned separately.",
                   "No renderer, model, GPU, or production job is started by this command.",
                   "A human must approve a plan before a separate executor may act."]
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Plan bounded, shot-scoped repairs without executing renders.")
    parser.add_argument("qc_report", type=Path)
    parser.add_argument("video_manifest", type=Path)
    parser.add_argument("--repair-history", type=Path)
    parser.add_argument("--max-attempts", type=int, default=2)
    parser.add_argument("--fail-on-blocked", action="store_true",
                        help="Write the repair plan, then stop downstream stages when QC is blocked.")
    parser.add_argument("--output", type=Path, default=Path("build/shot_repair_plan.json"))
    args = parser.parse_args()
    read = lambda path: json.loads(path.read_text(encoding="utf-8")) if path else None
    report = build_shot_repair_plan(read(args.qc_report), read(args.video_manifest),
                                    read(args.repair_history), max_attempts=args.max_attempts)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + chr(10), encoding="utf-8")
    print(f"Shot repair plan: {report['decision']} — {report['summary']['repairable_shot_count']} repairable, "
          f"{report['summary']['manual_intervention_count']} manual, "
          f"{report['summary']['untouched_shot_count']} untouched. No jobs executed.")
    if args.fail_on_blocked and report.get("qc_decision") == "blocked":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
