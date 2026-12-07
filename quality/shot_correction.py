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
    if code == "abrupt_visual_change_suspected":
        issues = (sequence or {}).get("temporal_issues", [])
        return {"issue": code, "evidence": issues,
                "suggested_action": "Inspect the flagged timestamps for an unintended jump, missing transition or abrupt appearance change. If it is an intentional cut or action beat, retain it and do not regenerate the shot.",
                "preserve": ["approved shot timing and intended cuts", "character and environment references", "camera intent"]}
    if code == "low_visual_change_stretch":
        issues = (sequence or {}).get("temporal_issues", [])
        return {"issue": code, "evidence": issues,
                "suggested_action": "Review the flagged interval for an unintended freeze. Compare against the intended action and camera movement before deciding whether motion generation needs correction.",
                "preserve": ["intentional stillness", "character identity and appearance", "shot duration and framing"]}
    if code == "face_appearance_requires_review":
        return {"issue": code, "suggested_action": "Inspect the face-analysis evidence and compare the candidate against the approved character reference. A low-confidence or missing face is not proof of an identity mismatch; correct only after a reviewer confirms a visual defect.",
                "preserve": ["approved character identity reference", "hairstyle and wardrobe", "pose, framing and lighting"]}
    if code == "face_appearance_mismatch":
        return {"issue": code, "suggested_action": "Compare the flagged face crop with the approved character reference. Correct only the face appearance while retaining hairstyle, wardrobe, pose, framing and all approved references.",
                "preserve": ["approved character identity reference", "hairstyle and wardrobe", "pose, framing and lighting"]}
    if code == "region_appearance_mismatch":
        return {"issue": code, "suggested_action": "Inspect the reported region and its best-matching approved reference. Correct only that face, hairstyle, wardrobe, prop or environment region; retain all passing regions.",
                "preserve": ["all passing appearance regions", "approved reference assets", "shot composition"]}
    if code == "semantic_visual_review":
        return {"issue": code, "suggested_action": "Inspect the semantic similarity evidence and compare the generated frame with the approved reference and shot intent. Similarity is a broad visual signal, not proof of a character or object mismatch.",
                "preserve": ["approved reference assets", "intended scene content and composition", "all passing continuity constraints"]}
    if code == "technical_image_issue":
        return {"issue": code, "suggested_action": "Check the source image dimensions, file integrity and export path first. Prefer repairing a technical file or export problem over regenerating the creative image.",
                "preserve": ["original creative prompt", "approved references and generation settings"]}
    if code == "technical_video_issue":
        return {"issue": code, "suggested_action": "Inspect the reported video stream or resolution issue. Prefer a technical export or encoding fix; do not regenerate visual content unless the source frames themselves are defective.",
                "preserve": ["approved visual content", "shot composition and continuity", "source keyframes"]}
    if code == "no_frames_supplied":
        return {"issue": code, "suggested_action": "Supply sampled frames and rerun sequence analysis; do not regenerate solely because analysis input is missing.",
                "preserve": ["existing generated media and all generation settings"]}
    return {"issue": code, "suggested_action": "Inspect the reported issue and decide whether a targeted correction is warranted.",
            "preserve": ["original prompt", "approved reference assets", "generation settings"]}


def _report_index(report: dict[str, Any] | None, collection_keys: tuple[str, ...], label: str) -> dict[str, dict[str, Any]]:
    if report is None:
        return {}
    entries = None
    for key in collection_keys:
        if isinstance(report.get(key), list):
            entries = report[key]
            break
    if entries is None:
        raise ValueError(f"{label} report must contain one of {collection_keys}")
    indexed = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError(f"{label} report entries must be objects")
        key = entry.get("asset_id") or entry.get("shot_id") or entry.get("job_id")
        if key is not None:
            if str(key) in indexed:
                raise ValueError(f"{label} report contains duplicate key {key}")
            indexed[str(key)] = entry
    return indexed


def build_shot_correction_plan(review_package: dict[str, Any],
                               sequence_report: dict[str, Any] | None = None,
                               character_review_report: dict[str, Any] | None = None,
                               visual_consistency_report: dict[str, Any] | None = None,
                               face_report: dict[str, Any] | None = None,
                               region_report: dict[str, Any] | None = None,
                               temporal_report: dict[str, Any] | None = None,
                               video_report: dict[str, Any] | None = None) -> dict[str, Any]:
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
    character_by_shot = _report_index(character_review_report, ("shots",), "character review")
    visual_by_asset = _report_index(visual_consistency_report, ("assets",), "visual consistency")
    face_by_asset = _report_index(face_report, ("results",), "face")
    region_by_asset: dict[str, list[dict[str, Any]]] = {}
    if region_report is not None:
        if not isinstance(region_report.get("results"), list):
            raise ValueError("region report must contain results")
        for record in region_report["results"]:
            if not isinstance(record, dict) or not record.get("asset_id"):
                raise ValueError("each region result needs asset_id")
            region_by_asset.setdefault(str(record["asset_id"]), []).append(record)
    temporal_by_asset = _report_index(temporal_report, ("results",), "temporal")
    video_by_asset = _report_index(video_report, ("assets", "results"), "video")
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
        evidence = []
        def add_evidence(source: str, record: dict[str, Any] | None) -> None:
            if record is not None:
                evidence.append({"source": source, "record": record})
        add_evidence("character_review", character_by_shot.get(str(shot_id)) if shot_id else None)
        add_evidence("visual_consistency", visual_by_asset.get(str(item.get("asset_id"))))
        add_evidence("face", face_by_asset.get(str(item.get("asset_id"))))
        for region_evidence in region_by_asset.get(str(item.get("asset_id")), []):
            add_evidence("region", region_evidence)
        add_evidence("temporal", temporal_by_asset.get(str(item.get("asset_id"))))
        add_evidence("video", video_by_asset.get(str(item.get("asset_id"))))
        temporal_record = temporal_by_asset.get(str(item.get("asset_id")))
        temporal_issues = temporal_record.get("issues", []) if temporal_record else []
        temporal_codes = [x.get("code") for x in temporal_issues if isinstance(x, dict)]
        evidence_codes = []
        face_record = face_by_asset.get(str(item.get("asset_id")))
        region_records = region_by_asset.get(str(item.get("asset_id")), [])
        if any(x.get("status") == "review" for x in region_records):
            evidence_codes.append("region_appearance_requires_review")
        if face_record and face_record.get("status") == "review":
            if any(x.get("status") == "review" for x in face_record.get("faces", [])):
                evidence_codes.append("face_appearance_mismatch")
            else:
                evidence_codes.append("face_appearance_requires_review")
        character_record = character_by_shot.get(str(shot_id)) if shot_id else None
        if character_record:
            codes.extend(character_record.get("reason_codes") or [])
        visual_record = visual_by_asset.get(str(item.get("asset_id")))
        if visual_record:
            codes.extend(visual_record.get("reason_codes") or [])
            checks = visual_record.get("checks") or {}
            semantic = checks.get("semantic") or {}
            if semantic.get("status") not in {None, "not_enabled", "pass", "technical_pass", "inspected", "success", "succeeded"}:
                evidence_codes.append("semantic_visual_review")
            technical = checks.get("technical") or {}
            if technical.get("status") in {"failed", "blocked"}:
                evidence_codes.append("technical_image_issue")
        if "abrupt_visual_change_suspected" in temporal_codes:
            evidence_codes.append("abrupt_visual_change_suspected")
        if "low_visual_change_stretch" in temporal_codes:
            evidence_codes.append("low_visual_change_stretch")
        video_record = video_by_asset.get(str(item.get("asset_id")))
        if video_record and video_record.get("status") in {"failed", "review"}:
            evidence_codes.append("technical_video_issue")
        corrections = []
        seen = set()
        codes.extend(evidence_codes)
        for code in codes:
            if code in seen:
                continue
            seen.add(code)
            context = dict(sequence or {})
            context["temporal_issues"] = [x for x in temporal_issues if isinstance(x, dict) and x.get("code") == code]
            context["region_checks"] = region_records or (sequence or {}).get("region_checks", [])
            corrections.append(_correction_for(str(code), context))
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
            "diagnostic_evidence": evidence,
            "diagnostic_evidence_count": len(evidence),
            "human_edit": {"approved": False, "reviewer": None,
                           "revised_prompt": None, "notes": None},
            "execution_status": "draft_only_not_executable"
        })
    from quality.correction_router import route_correction_plan
    plan = {"schema_version": "1.0.0", "project_id": review_package.get("project_id"),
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
    return route_correction_plan(plan)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draft shot-level correction briefs from a visual review package.")
    parser.add_argument("review_package", type=Path)
    parser.add_argument("--sequence-report", type=Path)
    parser.add_argument("--character-review-report", type=Path)
    parser.add_argument("--visual-consistency-report", type=Path)
    parser.add_argument("--face-report", type=Path)
    parser.add_argument("--region-report", type=Path)
    parser.add_argument("--temporal-report", type=Path)
    parser.add_argument("--video-report", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/shot_correction_plan.json"))
    args = parser.parse_args()
    review = json.loads(args.review_package.read_text(encoding="utf-8"))
    sequence = json.loads(args.sequence_report.read_text(encoding="utf-8")) if args.sequence_report else None
    def optional(path: Path | None) -> dict[str, Any] | None:
        return json.loads(path.read_text(encoding="utf-8")) if path else None
    plan = build_shot_correction_plan(review, sequence,
        optional(args.character_review_report), optional(args.visual_consistency_report),
        optional(args.face_report), optional(args.region_report),
        optional(args.temporal_report), optional(args.video_report))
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
    output.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"asset_id": asset_id, "execution_status": item["execution_status"],
            "output_path": output_path,
            "message": "Revised prompt approved. Original generation settings are locked; no generation has been executed."}
