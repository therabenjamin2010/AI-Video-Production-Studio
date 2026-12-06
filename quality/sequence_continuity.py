"""Sequence-level character and prop continuity from explicitly mapped detections.

This module audits frame-to-frame presence and joins optional region appearance
signals. Entity IDs must be supplied by a human-reviewed mapping; tracks and
detections are never promoted to identities automatically.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any


def build_sequence_continuity(expected_plan: dict[str, Any],
                              clips: list[dict[str, Any]],
                              region_report: dict[str, Any] | None = None) -> dict[str, Any]:
    shots = expected_plan.get("shots")
    if not isinstance(shots, list):
        raise ValueError("expected plan must contain a shots list")
    expected_by_shot: dict[str, set[str]] = {}
    order: list[str] = []
    for shot in shots:
        if not isinstance(shot, dict) or not str(shot.get("shot_id", "")).strip():
            raise ValueError("each shot needs shot_id")
        sid = str(shot["shot_id"])
        if sid in expected_by_shot:
            raise ValueError(f"duplicate shot_id: {sid}")
        order.append(sid)
        expected_by_shot[sid] = {
            str(x.get("entity_id")) for x in shot.get("expected_entities", [])
            if isinstance(x, dict) and x.get("entity_id")
        }
    if not isinstance(clips, list):
        raise ValueError("clips must be a list")
    observed_by_shot: dict[str, set[str]] = {sid: set() for sid in order}
    track_map: dict[tuple[str, str], set[str]] = {}
    shot_records: dict[str, dict[str, Any]] = {}
    for clip in clips:
        if not isinstance(clip, dict) or not clip.get("shot_id"):
            raise ValueError("each clip needs shot_id")
        sid = str(clip["shot_id"])
        if sid not in expected_by_shot:
            raise ValueError(f"clip references unknown shot_id: {sid}")
        frames = clip.get("frames", [])
        if not isinstance(frames, list):
            raise ValueError("clip frames must be a list")
        seen_frames = 0
        unassigned = 0
        duplicate_entities = []
        per_frame_presence = []
        for frame_index, frame in enumerate(frames):
            if not isinstance(frame, dict) or not isinstance(frame.get("detections", []), list):
                raise ValueError("each frame must contain a detections list")
            entities = []
            for detection in frame.get("detections", []):
                if not isinstance(detection, dict):
                    raise ValueError("detections must be objects")
                entity_id = detection.get("entity_id")
                track_id = detection.get("track_id")
                if not entity_id:
                    unassigned += 1
                    continue
                entity_id = str(entity_id)
                entities.append(entity_id)
                observed_by_shot[sid].add(entity_id)
                if track_id:
                    track_map.setdefault((sid, entity_id), set()).add(str(track_id))
            duplicates = sorted({x for x in entities if entities.count(x) > 1})
            if duplicates:
                duplicate_entities.extend(duplicates)
            per_frame_presence.append({"frame_index": frame_index,
                "timestamp_seconds": frame.get("timestamp_seconds"),
                "entity_ids": sorted(set(entities)), "duplicate_entity_ids": duplicates})
            seen_frames += 1
        shot_records[sid] = {"shot_id": sid, "frame_count": seen_frames,
            "observed_entity_ids": sorted(observed_by_shot[sid]),
            "unassigned_detection_count": unassigned,
            "duplicate_entity_ids": sorted(set(duplicate_entities)),
            "frames": per_frame_presence}

    region_by_shot: dict[str, list[dict[str, Any]]] = {}
    if region_report is not None:
        if not isinstance(region_report.get("results"), list):
            raise ValueError("region report must contain results list")
        for result in region_report["results"]:
            sid = result.get("shot_id")
            if sid is None:
                continue
            sid = str(sid)
            if sid not in expected_by_shot:
                raise ValueError(f"region result references unknown shot_id: {sid}")
            region_by_shot.setdefault(sid, []).append({
                "entity_id": result.get("entity_id"),
                "region_type": result.get("region_type"),
                "status": result.get("status", "unknown"),
                "reason": result.get("reason")
            })

    records = []
    previous_state: dict[str, set[str]] = {}
    for sid in order:
        expected = expected_by_shot[sid]
        observed = observed_by_shot[sid]
        missing = sorted(expected - observed)
        unexpected = sorted(observed - expected)
        clip = shot_records.get(sid, {"shot_id": sid, "frame_count": 0,
            "observed_entity_ids": [], "unassigned_detection_count": 0,
            "duplicate_entity_ids": [], "frames": []})
        reasons = []
        if clip["frame_count"] == 0:
            reasons.append("no_frames_supplied")
        if missing:
            reasons.append("expected_entity_not_detected")
        if unexpected:
            reasons.append("unexpected_entity_detected")
        if clip["unassigned_detection_count"]:
            reasons.append("unassigned_detection_requires_human_mapping")
        if clip["duplicate_entity_ids"]:
            reasons.append("duplicate_entity_detection_in_frame")
        regions = region_by_shot.get(sid, [])
        if any(x["status"] != "pass" for x in regions):
            reasons.append("region_appearance_requires_review")
        current_state = observed
        disappeared = sorted(previous_state.get("__all__", set()) - current_state)
        reappeared = sorted(current_state - previous_state.get("__all__", set()))
        # These are sequence observations, not errors: expected shot plans may intentionally cut away.
        records.append({**clip, "expected_entity_ids": sorted(expected),
            "missing_entity_ids": missing, "unexpected_entity_ids": unexpected,
            "region_checks": regions, "entities_absent_vs_previous_shot": disappeared,
            "entities_new_vs_previous_shot": reappeared,
            "status": "review" if reasons else "pass", "reason_codes": reasons})
        previous_state["__all__"] = current_state

    transitions = []
    for left, right in zip(records, records[1:]):
        transitions.append({"from_shot_id": left["shot_id"], "to_shot_id": right["shot_id"],
            "shared_entity_ids": sorted(set(left["observed_entity_ids"]) & set(right["observed_entity_ids"])),
            "left_only_entity_ids": sorted(set(left["observed_entity_ids"]) - set(right["observed_entity_ids"])),
            "right_only_entity_ids": sorted(set(right["observed_entity_ids"]) - set(left["observed_entity_ids"]))})
    review_count = sum(x["status"] == "review" for x in records)
    return {"schema_version": "1.0.0", "engine": "sequence_character_prop_continuity",
        "summary": {"shot_count": len(records), "review_count": review_count,
                    "pass_count": len(records) - review_count,
                    "unassigned_detection_count": sum(x["unassigned_detection_count"] for x in records)},
        "shots": records, "transitions": transitions,
        "identity_mapping_source": "human_reviewed_entity_id_fields",
        "model_inference_performed": False,
        "limitations": ["This audit uses explicit entity_id labels and does not recognize identities.",
            "A missing entity may be an intentional off-screen or off-camera event; review against shot intent.",
            "Presence and region similarity do not prove action, wardrobe, hairstyle or prop correctness.",
            "Camera cuts and occlusion can fragment tracks; track IDs are informational only.",
            "Human approval is required before accepting continuity decisions."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit mapped character and prop presence across ordered shots.")
    parser.add_argument("input", type=Path, help="JSON with expected_plan, clips and optional region_report")
    parser.add_argument("--output", type=Path, default=Path("build/sequence_continuity_report.json"))
    args = parser.parse_args()
    doc = json.loads(args.input.read_text(encoding="utf-8"))
    report = build_sequence_continuity(doc["expected_plan"], doc.get("clips", []), doc.get("region_report"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    print(f"Sequence continuity: {report['summary']['review_count']} of {report['summary']['shot_count']} shots need review.")


if __name__ == "__main__":
    main()
