"""Film-level continuity graph audit over explicit expected and observed metadata.

This engine validates shot order, entity presence, state continuity and scene context.
Observed records must come from a configured local detector/adapter or human review;
this module does not recognize characters, props or locations from pixels.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any

STATE_FIELDS = ("wardrobe", "hairstyle", "props", "appearance_state")
CONTEXT_FIELDS = ("location_id", "time_of_day", "environment_id")


def _mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    return value


def audit_film_continuity(document: dict[str, Any]) -> dict[str, Any]:
    shots = document.get("shots")
    if not isinstance(shots, list):
        raise ValueError("input must contain a shots list")
    ordered = sorted(shots, key=lambda x: (int(x.get("sequence", 0)), str(x.get("shot_id", ""))))
    previous: dict[str, dict[str, Any]] = {}
    results = []
    graph_edges = []
    for index, shot in enumerate(ordered):
        if not isinstance(shot, dict) or not shot.get("shot_id"):
            raise ValueError("each shot needs shot_id")
        shot_id = str(shot["shot_id"])
        expected = shot.get("expected_entities", [])
        observed = shot.get("observed_entities", [])
        if not isinstance(expected, list) or not isinstance(observed, list):
            raise ValueError(f"{shot_id}: expected_entities and observed_entities must be lists")
        expected_map = {}
        observed_map = {}
        for entity in expected:
            entity = _mapping(entity, "expected entity")
            entity_id = str(entity.get("entity_id", "")).strip()
            if not entity_id or entity_id in expected_map:
                raise ValueError(f"{shot_id}: expected entity IDs must be unique and non-empty")
            expected_map[entity_id] = entity
        for entity in observed:
            entity = _mapping(entity, "observed entity")
            entity_id = str(entity.get("entity_id", "")).strip()
            if not entity_id or entity_id in observed_map:
                raise ValueError(f"{shot_id}: observed entity IDs must be unique and non-empty")
            observed_map[entity_id] = entity
        issues = []
        unassigned_count = shot.get("unassigned_detection_count", 0)
        if not isinstance(unassigned_count, int) or unassigned_count < 0:
            raise ValueError(f"{shot_id}: unassigned_detection_count must be a non-negative integer")
        if unassigned_count:
            issues.append({"code": "unassigned_detection_requires_review",
                           "count": unassigned_count})
        duplicate_count = shot.get("duplicate_entity_detection_count", 0)
        if not isinstance(duplicate_count, int) or duplicate_count < 0:
            raise ValueError(f"{shot_id}: duplicate_entity_detection_count must be a non-negative integer")
        if duplicate_count:
            issues.append({"code": "duplicate_entity_detections_requires_review",
                           "count": duplicate_count})
        for entity_id in sorted(expected_map.keys() - observed_map.keys()):
            issues.append({"code": "expected_entity_missing", "entity_id": entity_id})
        for entity_id in sorted(observed_map.keys() - expected_map.keys()):
            issues.append({"code": "unexpected_entity_observed", "entity_id": entity_id})
        for entity_id in sorted(expected_map.keys() & observed_map.keys()):
            exp, obs = expected_map[entity_id], observed_map[entity_id]
            for field in STATE_FIELDS + CONTEXT_FIELDS:
                expected_value = exp.get(field)
                observed_value = obs.get(field)
                if expected_value is not None and observed_value is not None and expected_value != observed_value:
                    issues.append({"code": "entity_state_mismatch" if field in STATE_FIELDS else "shot_context_mismatch",
                                   "entity_id": entity_id, "field": field,
                                   "expected": expected_value, "observed": observed_value})
            prior = previous.get(entity_id)
            if prior:
                for field in STATE_FIELDS:
                    before = prior.get(field)
                    now = obs.get(field)
                    declared = exp.get(field)
                    if before is not None and now is not None and before != now and declared == before:
                        issues.append({"code": "cross_shot_state_discontinuity", "entity_id": entity_id,
                                       "field": field, "previous": before, "current": now})
                graph_edges.append({"from_shot": prior["shot_id"], "to_shot": shot_id,
                                    "entity_id": entity_id, "relation": "continues"})
            snapshot = {field: obs.get(field) for field in STATE_FIELDS + CONTEXT_FIELDS}
            snapshot["shot_id"] = shot_id
            previous[entity_id] = snapshot
        status = "review" if issues else ("pass" if expected_map or observed_map else "not_compared")
        results.append({"asset_id": shot_id, "shot_id": shot_id, "sequence": shot.get("sequence", index),
                        "status": status, "expected_entity_count": len(expected_map),
                        "observed_entity_count": len(observed_map), "issues": issues})
    summary = {"shot_count": len(results),
               "pass_count": sum(x["status"] == "pass" for x in results),
               "review_count": sum(x["status"] == "review" for x in results),
               "not_compared_count": sum(x["status"] == "not_compared" for x in results)}
    return {"schema_version": "1.0.0", "engine": "film_level_continuity_graph",
            "summary": summary, "results": results, "continuity_edges": graph_edges,
            "observation_source": document.get("observation_source", "unspecified"),
            "inference_performed": False,
            "limitations": ["This audit compares supplied structured metadata; it does not inspect image or video pixels.",
                            "Observed entity labels and state values must be supplied by a configured detector adapter or human reviewer.",
                            "A missing observation is not proof that an entity is visually absent; it triggers review.",
                            "Continuity passes do not replace creative human review."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit character, prop, wardrobe and environment continuity across a film.")
    parser.add_argument("input", type=Path, help="JSON with ordered shots and expected/observed entities")
    parser.add_argument("--output", type=Path, default=Path("build/film_continuity_report.json"))
    args = parser.parse_args()
    report = audit_film_continuity(json.loads(args.input.read_text(encoding="utf-8")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    s = report["summary"]
    print(f"Audited {s['shot_count']} shots: {s['pass_count']} pass, {s['review_count']} review.")


if __name__ == "__main__":
    main()
