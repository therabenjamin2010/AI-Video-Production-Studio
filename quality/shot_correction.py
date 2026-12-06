"""Draft targeted, reference-preserving shot correction briefs from review findings.

This module does not rewrite prompts or run generation. A person must inspect,
edit and approve the proposed correction before a retry can be prepared.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any


def _correction_for(code: str, sequence: dict[str, Any] | None) -> dict[str, Any]:
    if code == "expected_entity_not_detected":
        missing = (sequence or {}).get("missing_entity_ids", [])
        return {"issue": code, "target_entity_ids": missing,
                "suggested_action": "Recompose the shot so the specified expected subject or prop is clearly visible, unless the approved shot intent explicitly places it off-screen.",
                "preserve": ["approved character appearance", "wardrobe and hairstyle", "environment and lighting", "camera intent and screen direction"]}
    if code == "unexpected_entity_detected":
        unexpected = (sequence or {}).get("unexpected_entity_ids", [])
        return {"issue": code, "target_entity_ids": unexpected,
                "suggested_action": "Remove or correctly account for the unexpected subject or prop; do not remove any required cast member.",
                "preserve": ["all expected subjects", "approved props", "environment and composition"]}
    if code == "region_appearance_requires_review":
        checks = (sequence or {}).get("region_checks", [])
        failed = [x for x in checks if x.get("status") != "pass"]
        return {"issue": code, "region_checks": failed,
                "suggested_action": "Compare the flagged face, hairstyle, wardrobe, prop or environment region against its approved reference and correct only the mismatching region.",
                "preserve": ["unflagged appearance regions", "character identity references", "shot framing and camera intent"]}
    if code == "duplicate_entity_detection_in_frame":
        return {"issue": code, "suggested_action": "Inspect the frame for duplicated instances of the same mapped entity and correct the composition if the duplicate is not intentional.",
                "preserve": ["single intended instance per entity", "approved appearance and scene layout"]}
    if code == "unassigned_detection_requires_human_mapping":
        return {"issue": code, "suggested_action": "Have a reviewer map the unassigned detection to a known character or prop, or mark it as an intentional background extra before changing the image.",
                "preserve": ["all current approved identities until mapping is resolved"]}
    if code == "no_frames_supplied":
        return {"issue": code, "suggested_action": "Supply sampled frames and rerun sequence analysis; do not regenerate solely because analysis input is missing.",
                "preserve": ["existing generated media and all generation settings"]}
    return {"issue": code, "suggested_action": "Inspect the reported issue and decide whether a targeted correction is warranted.",
            "preserve": ["original prompt", "approved reference assets", "generation settings"]}


def build_shot_correction_plan(review_package: dict[str, Any],
                               sequence_report: dict[str, Any] | None = None) -> dict[str, Any]:
    queue = review_package.get("regeneration_queue")
    if not isinstance(queue, list):
        raise ValueError("review package must contain a regeneration_queue list")
    sequence_by_shot: dict[str, dict[str, Any]] = {}
    if sequence_report is not None:
        shots = sequence_report.get("shots")
        if not isinstance(shots, list):
            raise ValueError("sequence report must contain a shots list")
        for shot in shots:
            sid = str(shot.get("shot_id", "")).strip()
            if not sid:
                raise ValueError("each sequence result needs shot_id")
            if sid in sequence_by_shot:
                raise ValueError(f"duplicate sequence result for shot {sid}")
            sequence_by_shot[sid] = shot
    plans = []
    for item in queue:
        if not isinstance(item, dict):
            raise ValueError("each queue item must be an object")
        request = item.get("regeneration_request")
        if not isinstance(request, dict):
            continue
        shot_id = request.get("shot_id")
        sequence = sequence_by_shot.get(str(shot_id)) if shot_id else None
        codes = list(item.get("reason_codes") or [])
        if sequence:
            codes.extend(sequence.get("reason_codes") or [])
        corrections = []
        seen = set()
        for code in codes:
            if code in seen:
                continue
            seen.add(code)
            corrections.append(_correction_for(str(code), sequence))
        plans.append({
            "asset_id": item.get("asset_id"), "shot_id": shot_id,
            "review_status": item.get("status"),
            "original_prompt": request.get("prompt"),
            "original_negative_prompt": request.get("negative_prompt", ""),
            "preserved_generation_settings": {
                key: request.get(key) for key in (
                    "width", "height", "seed", "reference_asset_ids",
                    "reference_image_filename", "reference_strength",
                    "lora_name", "lora_model_strength", "lora_clip_strength",
                    "consistency_profile_id") if key in request
            },
            "corrections": corrections,
            "human_edit": {"approved": False, "reviewer": None,
                           "revised_prompt": None, "notes": None},
            "execution_status": "draft_only_not_executable"
        })
    return {"schema_version": "1.0.0", "project_id": review_package.get("project_id"),
            "decision_policy": "human_review_and_prompt_approval_required",
            "automatic_prompt_rewrite_performed": False,
            "automatic_generation_performed": False,
            "summary": {"correction_count": len(plans),
                        "human_approval_pending": len(plans)},
            "corrections": plans,
            "limitations": ["Suggested actions are review aids, not verified diagnoses.",
                "Original prompts and generation settings are preserved; no prompt is rewritten.",
                "Only a human-approved revised prompt may be used in a later regeneration request.",
                "A missing frame sample is an analysis-input problem, not proof that a shot needs regeneration."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Draft shot-level correction briefs from a visual review package.")
    parser.add_argument("review_package", type=Path)
    parser.add_argument("--sequence-report", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/shot_correction_plan.json"))
    args = parser.parse_args()
    review = json.loads(args.review_package.read_text(encoding="utf-8"))
    sequence = json.loads(args.sequence_report.read_text(encoding="utf-8")) if args.sequence_report else None
    plan = build_shot_correction_plan(review, sequence)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Prepared {plan['summary']['correction_count']} human-review correction brief(s); no prompts or media were changed.")


if __name__ == "__main__":
    main()


def approve_shot_correction(root: Path, asset_id: str, reviewer: str,
                            revised_prompt: str, notes: str = "",
                            plan_path: str = "build/shot_correction_plan.json",
                            review_path: str = "build/visual_review_package.json",
                            output_path: str = "build/approved_shot_corrections.json") -> dict[str, Any]:
    """Record explicit human approval for a revised prompt; never runs inference."""
    reviewer = reviewer.strip()
    revised_prompt = revised_prompt.strip()
    if not reviewer or not revised_prompt:
        raise ValueError("reviewer and revised_prompt are required")
    def safe_file(value: str) -> Path:
        path = (root / value).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError("correction file path escapes the studio directory")
        return path
    plan_file, review_file, output = map(safe_file, (plan_path, review_path, output_path))
    if not plan_file.is_file() or not review_file.is_file():
        raise ValueError("shot correction plan and visual review package are required")
    plan = json.loads(plan_file.read_text(encoding="utf-8"))
    review = json.loads(review_file.read_text(encoding="utf-8"))
    if plan.get("automatic_prompt_rewrite_performed") is not False or plan.get("automatic_generation_performed") is not False:
        raise ValueError("shot correction plan failed the human-gated safety check")
    draft = next((x for x in plan.get("corrections", []) if x.get("asset_id") == asset_id), None)
    if draft is None:
        raise ValueError("asset has no shot correction draft")
    queued = next((x for x in review.get("regeneration_queue", [])
                   if x.get("asset_id") == asset_id), None)
    if queued is None or not isinstance(queued.get("regeneration_request"), dict):
        raise ValueError("original regeneration request is unavailable")
    original = queued["regeneration_request"]
    if original.get("prompt") != draft.get("original_prompt"):
        raise ValueError("correction draft no longer matches the original prompt; rebuild the plan")
    if output.is_file():
        doc = json.loads(output.read_text(encoding="utf-8"))
    else:
        doc = {"schema_version": "1.0.0", "automatic_prompt_rewrite_performed": False,
               "automatic_generation_performed": False, "approved_corrections": []}
    existing = next((x for x in doc.get("approved_corrections", [])
                     if x.get("approval", {}).get("asset_id") == asset_id), None)
    if existing:
        raise ValueError("this asset already has an approved correction; resolve it before approving another")
    item = {
        "approval": {"asset_id": asset_id, "approved": True, "reviewer": reviewer,
                     "notes": notes.strip()},
        "shot_id": draft.get("shot_id"),
        "original_request": original,
        "revised_prompt": revised_prompt,
        "locked_fields": ["negative_prompt", "width", "height", "seed",
                          "reference_asset_ids", "reference_image_filename",
                          "reference_strength", "lora_name", "lora_model_strength",
                          "lora_clip_strength", "consistency_profile_id",
                          "job_id", "project_id", "asset_id", "subject_type", "subject_id"],
        "execution_status": "approved_not_executed"
    }
    doc["approved_corrections"].append(item)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    return {"asset_id": asset_id, "execution_status": item["execution_status"],
            "output_path": output_path,
            "message": "Revised prompt approved. Original generation settings are locked; no generation has been executed."}
