"""Unified human-review package for appearance, tracking and film continuity."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any


def _index_mapping(mapping: dict[str, str] | None, label: str) -> dict[str, str]:
    if mapping is None:
        return {}
    if not isinstance(mapping, dict):
        raise ValueError(f"{label} must be an object")
    clean = {}
    for key, value in mapping.items():
        if not str(key).strip() or not str(value).strip():
            raise ValueError(f"{label} keys and values must be non-empty")
        clean[str(key)] = str(value)
    return clean


def build_character_review_package(expected_plan: dict[str, Any],
                                    appearance_report: dict[str, Any] | None = None,
                                    tracking_report: dict[str, Any] | None = None,
                                    film_continuity_report: dict[str, Any] | None = None,
                                    detection_to_shot: dict[str, str] | None = None,
                                    clip_to_shot: dict[str, str] | None = None,
                                    sequence_continuity_report: dict[str, Any] | None = None) -> dict[str, Any]:
    """Combine supplied reports without promoting candidate matches to identities."""
    shots = expected_plan.get("shots")
    if not isinstance(shots, list):
        raise ValueError("expected plan must contain a shots list")
    shot_map: dict[str, dict[str, Any]] = {}
    for item in shots:
        if not isinstance(item, dict) or not str(item.get("shot_id", "")).strip():
            raise ValueError("each expected shot needs a shot_id")
        shot_id = str(item["shot_id"])
        if shot_id in shot_map:
            raise ValueError(f"duplicate shot_id: {shot_id}")
        shot_map[shot_id] = item

    detection_map = _index_mapping(detection_to_shot, "detection_to_shot")
    clip_map = _index_mapping(clip_to_shot, "clip_to_shot")
    appearance_by_shot: dict[str, list[dict[str, Any]]] = {}
    tracking_by_shot: dict[str, list[dict[str, Any]]] = {}
    continuity_by_shot: dict[str, dict[str, Any]] = {}

    if appearance_report is not None:
        if not isinstance(appearance_report.get("results"), list):
            raise ValueError("appearance report must contain a results list")
        for result in appearance_report["results"]:
            detection_id = str(result.get("detection_id", "")).strip()
            if not detection_id:
                raise ValueError("appearance result needs detection_id")
            shot_id = detection_map.get(detection_id) or result.get("shot_id") or result.get("asset_id")
            if not shot_id:
                continue
            shot_id = str(shot_id)
            if shot_id not in shot_map:
                raise ValueError(f"appearance detection {detection_id} maps to unknown shot {shot_id}")
            appearance_by_shot.setdefault(shot_id, []).append({
                "detection_id": detection_id,
                "candidate_strength": result.get("candidate_strength", "unknown"),
                "ranked_candidates": result.get("ranked_candidates", []),
                "assignment_status": result.get("assignment_status", "human_review_required"),
                "approved_entity_id": result.get("approved_entity_id")
            })

    if tracking_report is not None:
        if not isinstance(tracking_report.get("results"), list):
            raise ValueError("tracking report must contain a results list")
        for result in tracking_report["results"]:
            clip_id = str(result.get("asset_id", "")).strip()
            if not clip_id:
                raise ValueError("tracking result needs asset_id")
            shot_id = clip_map.get(clip_id) or result.get("shot_id") or clip_id
            shot_id = str(shot_id)
            if shot_id not in shot_map:
                raise ValueError(f"tracking clip {clip_id} maps to unknown shot {shot_id}")
            tracking_by_shot.setdefault(shot_id, []).append({
                "clip_id": clip_id, "status": result.get("status", "unknown"),
                "issues": result.get("issues", []), "tracks": result.get("tracks", []),
                "identity_recognition_performed": result.get("identity_recognition_performed", False)
            })

    if film_continuity_report is not None:
        if not isinstance(film_continuity_report.get("results"), list):
            raise ValueError("film continuity report must contain a results list")
        for result in film_continuity_report["results"]:
            shot_id = str(result.get("shot_id") or result.get("asset_id") or "").strip()
            if not shot_id or shot_id not in shot_map:
                raise ValueError(f"film continuity result references unknown shot {shot_id}")
            if shot_id in continuity_by_shot:
                raise ValueError(f"duplicate film continuity result for shot {shot_id}")
            continuity_by_shot[shot_id] = result

    sequence_by_shot: dict[str, dict[str, Any]] = {}
    if sequence_continuity_report is not None:
        if not isinstance(sequence_continuity_report.get("shots"), list):
            raise ValueError("sequence continuity report must contain a shots list")
        for result in sequence_continuity_report["shots"]:
            shot_id = str(result.get("shot_id", "")).strip()
            if shot_id not in shot_map:
                raise ValueError(f"sequence continuity result references unknown shot {shot_id}")
            if shot_id in sequence_by_shot:
                raise ValueError(f"duplicate sequence continuity result for shot {shot_id}")
            sequence_by_shot[shot_id] = result

    records = []
    for shot_id, expected in shot_map.items():
        appearance = appearance_by_shot.get(shot_id, [])
        tracking = tracking_by_shot.get(shot_id, [])
        continuity = continuity_by_shot.get(shot_id)
        sequence_continuity = sequence_by_shot.get(shot_id)
        reasons = []
        if appearance:
            reasons.append("appearance_candidates_require_human_confirmation")
        if any(item["status"] != "pass" for item in tracking):
            reasons.append("character_tracking_requires_review")
        if continuity is None:
            reasons.append("film_continuity_result_missing")
        elif continuity.get("status") != "pass":
            reasons.append("film_continuity_requires_review")
        if sequence_continuity is None and sequence_continuity_report is not None:
            reasons.append("sequence_continuity_result_missing")
        elif sequence_continuity is not None and sequence_continuity.get("status") != "pass":
            reasons.extend(sequence_continuity.get("reason_codes", []) or ["sequence_continuity_requires_review"])
        records.append({
            "shot_id": shot_id, "sequence": expected.get("sequence"),
            "expected_entities": expected.get("expected_entities", []),
            "appearance_candidates": appearance, "tracking": tracking,
            "film_continuity": continuity, "sequence_continuity": sequence_continuity,
            "review_decision": "review" if reasons else "pass",
            "reason_codes": reasons,
            "human_decision": {"status": "pending", "reviewer": None, "notes": None}
        })

    return {
        "schema_version": "1.0.0",
        "engine": "unified_character_continuity_review",
        "decision_policy": "appearance_candidates_never_auto_approved; missing_or_nonpassing_enabled_checks_require_review",
        "enabled_checks": {"appearance": appearance_report is not None,
                           "tracking": tracking_report is not None,
                           "film_continuity": film_continuity_report is not None,
                           "sequence_continuity": sequence_continuity_report is not None},
        "summary": {
            "shot_count": len(records),
            "review_count": sum(x["review_decision"] == "review" for x in records),
            "pass_count": sum(x["review_decision"] == "pass" for x in records),
            "appearance_candidate_count": sum(len(x["appearance_candidates"]) for x in records),
            "tracking_issue_count": sum(len(t["issues"]) for x in records for t in x["tracking"])
        },
        "shots": records,
        "limitations": [
            "This package combines supplied reports; it performs no image or video inference.",
            "Appearance similarities are suggestions and never assign character identities.",
            "Tracking IDs are short-term box associations, not identity recognition.",
            "Human review is required before accepting any candidate identity or continuity decision."
        ]
    }

def main() -> None:
    parser = argparse.ArgumentParser(description="Combine appearance, tracking and film continuity reports into one shot review package.")
    parser.add_argument("input", type=Path, help="JSON containing expected_plan and optional report objects/mappings")
    parser.add_argument("--output", type=Path, default=Path("build/character_review_package.json"))
    args = parser.parse_args()
    document = json.loads(args.input.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or not isinstance(document.get("expected_plan"), dict):
        raise ValueError("input must contain an expected_plan object")
    package = build_character_review_package(
        document["expected_plan"],
        appearance_report=document.get("appearance_report"),
        tracking_report=document.get("tracking_report"),
        film_continuity_report=document.get("film_continuity_report"),
        sequence_continuity_report=document.get("sequence_continuity_report"),
        detection_to_shot=document.get("detection_to_shot"),
        clip_to_shot=document.get("clip_to_shot")
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(package, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = package["summary"]
    print(f"Prepared {summary['shot_count']} shots: {summary['review_count']} need review, "
          f"{summary['pass_count']} pass.")


if __name__ == "__main__":
    main()
