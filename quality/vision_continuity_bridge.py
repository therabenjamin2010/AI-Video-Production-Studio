"""Bridge human-reviewed local detections into the film continuity audit."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any


def build_film_continuity_input(expected_plan: dict[str, Any],
                                reviewed_identity_report: dict[str, Any],
                                asset_to_shot: dict[str, str] | None = None) -> dict[str, Any]:
    """Join approved detection identities to an ordered expected shot plan.

    Asset IDs map directly to shot IDs by default. Supply asset_to_shot when
    keyframe asset IDs differ. Unassigned detections are counted, never guessed.
    """
    expected_shots = expected_plan.get("shots")
    reviewed_results = reviewed_identity_report.get("results")
    if not isinstance(expected_shots, list):
        raise ValueError("expected plan must contain a shots list")
    if not isinstance(reviewed_results, list):
        raise ValueError("reviewed identity report must contain a results list")
    if reviewed_identity_report.get("identity_mapping_source") != "explicit_human_review":
        raise ValueError("identity report must come from explicit human review")
    if not str(reviewed_identity_report.get("reviewer", "")).strip():
        raise ValueError("identity report must name its human reviewer")

    shot_by_id: dict[str, dict[str, Any]] = {}
    for shot in expected_shots:
        if not isinstance(shot, dict) or not str(shot.get("shot_id", "")).strip():
            raise ValueError("each expected shot needs a shot_id")
        shot_id = str(shot["shot_id"])
        if shot_id in shot_by_id:
            raise ValueError(f"duplicate shot_id: {shot_id}")
        entities = shot.get("expected_entities", [])
        if not isinstance(entities, list):
            raise ValueError(f"{shot_id}: expected_entities must be a list")
        shot_by_id[shot_id] = dict(shot)

    mapping = asset_to_shot or {}
    if not isinstance(mapping, dict):
        raise ValueError("asset_to_shot must be an object")
    observed_by_shot: dict[str, dict[str, dict[str, Any]]] = {}
    unassigned_by_shot: dict[str, int] = {}
    duplicate_by_shot: dict[str, int] = {}
    seen_assets: set[str] = set()
    for result in reviewed_results:
        if not isinstance(result, dict):
            raise ValueError("each reviewed result must be an object")
        asset_id = str(result.get("asset_id", "")).strip()
        if not asset_id or asset_id in seen_assets:
            raise ValueError("reviewed asset IDs must be unique and non-empty")
        seen_assets.add(asset_id)
        shot_id = str(mapping.get(asset_id, asset_id)).strip()
        if shot_id not in shot_by_id:
            raise ValueError(f"reviewed asset {asset_id} maps to unknown shot {shot_id}")
        detections = result.get("observed_entities", [])
        if not isinstance(detections, list):
            raise ValueError(f"{asset_id}: observed_entities must be a list")
        observed_for_asset: set[str] = set()
        unassigned = 0
        for detection in detections:
            if not isinstance(detection, dict):
                raise ValueError(f"{asset_id}: each observed detection must be an object")
            entity_id = str(detection.get("entity_id") or "").strip()
            if not entity_id:
                unassigned += 1
                continue
            if entity_id in observed_for_asset:
                duplicate_by_shot[shot_id] = duplicate_by_shot.get(shot_id, 0) + 1
                continue
            observed_for_asset.add(entity_id)
            entity_map = observed_by_shot.setdefault(shot_id, {})
            record = entity_map.setdefault(entity_id, {
                "entity_id": entity_id, "detection_ids": [], "detections": [],
                "identity_assignment": "human_approved"
            })
            detection_id = detection.get("detection_id")
            if detection_id:
                record["detection_ids"].append(detection_id)
            record["detections"].append({
                "detection_id": detection_id,
                "class_name": detection.get("class_name"),
                "bbox": detection.get("bbox"),
                "confidence": detection.get("confidence")
            })
        unassigned_by_shot[shot_id] = unassigned_by_shot.get(shot_id, 0) + unassigned

    shots = []
    for shot_id, original in shot_by_id.items():
        shot = dict(original)
        shot["observed_entities"] = list(observed_by_shot.get(shot_id, {}).values())
        shot["unassigned_detection_count"] = unassigned_by_shot.get(shot_id, 0)
        shot["duplicate_entity_detection_count"] = duplicate_by_shot.get(shot_id, 0)
        shots.append(shot)
    return {
        "schema_version": "1.0.0",
        "shots": shots,
        "observation_source": "local_object_detector_with_human_identity_review",
        "identity_mapping_source": "explicit_human_review",
        "identity_reviewer": reviewed_identity_report["reviewer"],
        "model_identity_recognition_performed": False,
        "unassigned_detection_count": sum(unassigned_by_shot.values()),
        "limitations": [
            "Only human-approved detection-to-entity mappings become observed entities.",
            "Unassigned detections trigger review and are not guessed to be characters.",
            "Object detection does not verify wardrobe, hairstyle, prop ownership or scene context."
        ]
    }

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Join human-reviewed keyframe detections to an expected film shot plan."
    )
    parser.add_argument("expected_plan", type=Path, help="JSON containing the ordered shots and expected entities")
    parser.add_argument("reviewed_identities", type=Path, help="Output JSON from apply_human_identity_review")
    parser.add_argument("--asset-map", type=Path, help="Optional JSON object mapping keyframe asset IDs to shot IDs")
    parser.add_argument("--output", type=Path, default=Path("build/film_continuity_input.json"))
    args = parser.parse_args()
    expected = json.loads(args.expected_plan.read_text(encoding="utf-8"))
    reviewed = json.loads(args.reviewed_identities.read_text(encoding="utf-8"))
    asset_map = json.loads(args.asset_map.read_text(encoding="utf-8")) if args.asset_map else None
    result = build_film_continuity_input(expected, reviewed, asset_map)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    print(f"Prepared {len(result['shots'])} shots for film continuity audit; "
          f"{result['unassigned_detection_count']} detection(s) remain unassigned.")


if __name__ == "__main__":
    main()
