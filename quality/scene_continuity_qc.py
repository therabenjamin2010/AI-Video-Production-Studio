"""Cross-engine scene continuity QC gate for localized shot clips.

This stage validates the storyboard/continuity/video manifests and joins optional
pixel-analysis reports. Metadata checks are deterministic; visual identity/wardrobe
claims are made only when a configured analyzer supplies evidence.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from production.scene_continuity import build_scene_continuity


def _index(items: Any, key: str, label: str) -> dict[str, dict[str, Any]]:
    if not isinstance(items, list):
        raise ValueError(f"{label} must be an array")
    result: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict) or not item.get(key):
            raise ValueError(f"each {label} entry needs {key}")
        value = str(item[key])
        if value in result:
            raise ValueError(f"duplicate {key} in {label}: {value}")
        result[value] = item
    return result


def _report_map(report: dict[str, Any] | None, label: str) -> dict[str, dict[str, Any]] | None:
    if report is None:
        return None
    entries = report.get("results", report.get("assets"))
    if not isinstance(entries, list):
        raise ValueError(f"{label} report must contain results or assets")
    mapped = {}
    for item in entries:
        if isinstance(item, dict):
            asset_id = item.get("asset_id") or item.get("job_id") or item.get("shot_id")
            if asset_id:
                mapped[str(asset_id)] = item
    return mapped


def build_scene_continuity_qc(
    storyboard: dict[str, Any],
    continuity_manifest: dict[str, Any],
    video_manifest: dict[str, Any],
    technical_report: dict[str, Any],
    *,
    width: int | None = None,
    height: int | None = None,
    fps: int | None = None,
    temporal_report: dict[str, Any] | None = None,
    semantic_report: dict[str, Any] | None = None,
    face_report: dict[str, Any] | None = None,
    region_report: dict[str, Any] | None = None,
    film_report: dict[str, Any] | None = None,
    tracking_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate shot coverage, order, durations, engine metadata and optional visual evidence."""
    shots = storyboard.get("shots") if isinstance(storyboard, dict) else storyboard
    if not isinstance(shots, list) or not shots:
        raise ValueError("storyboard must contain a non-empty shots array")
    expected = build_scene_continuity(storyboard, width=width, height=height, fps=fps)
    expected_shots = expected["shots"]
    expected_scenes = {x["scene_id"]: x for x in expected["scenes"]}

    project_id = storyboard.get("project_id") if isinstance(storyboard, dict) else None
    if continuity_manifest.get("project_id") not in (None, project_id):
        raise ValueError("continuity manifest project_id does not match storyboard")
    actual_shots = continuity_manifest.get("shots")
    if not isinstance(actual_shots, dict):
        raise ValueError("continuity manifest must contain a shots object")
    actual_scenes = continuity_manifest.get("scenes")
    if not isinstance(actual_scenes, list):
        raise ValueError("continuity manifest must contain a scenes array")
    actual_scene_map = _index(actual_scenes, "scene_id", "continuity scenes")
    if actual_scene_map != expected_scenes or actual_shots != expected_shots:
        raise ValueError("continuity manifest is stale or differs from the current storyboard")

    requests = _index(video_manifest.get("requests"), "job_id", "video requests")
    results = _index(video_manifest.get("results"), "job_id", "video results")
    tech_entries = technical_report.get("assets")
    tech = _index(tech_entries, "asset_id", "technical QC assets")
    optional = {
        "temporal_motion": _report_map(temporal_report, "temporal"),
        "semantic_reference_similarity": _report_map(semantic_report, "semantic"),
        "face_appearance": _report_map(face_report, "face"),
        "wardrobe_environment_regions": _report_map(region_report, "region"),
        "observed_entity_continuity": _report_map(film_report, "film continuity"),
        "character_tracking": _report_map(tracking_report, "character tracking"),
    }
    shot_results = []
    job_by_shot: dict[str, str] = {}
    for shot in shots:
        shot_id = shot["shot_id"]
        context = expected_shots[shot_id]
        request_matches = [x for x in requests.values() if x.get("shot_id") == shot_id]
        issues = []
        if len(request_matches) != 1:
            issues.append({"code": "shot_request_cardinality_mismatch", "severity": "error",
                           "expected": 1, "observed": len(request_matches)})
            job_id = None
            result = None
            tech_record = None
        else:
            request = request_matches[0]
            job_id = str(request["job_id"])
            job_by_shot[shot_id] = job_id
            result = results.get(job_id)
            tech_record = tech.get(job_id)
            if request.get("scene_id") != context["scene_id"]:
                issues.append({"code": "scene_id_mismatch", "severity": "error"})
            if request.get("duration_seconds") is not None and abs(
                float(request["duration_seconds"]) - context["shot_duration_seconds"]
            ) > 0.05:
                issues.append({"code": "shot_duration_mismatch", "severity": "error",
                               "expected": context["shot_duration_seconds"],
                               "observed": request["duration_seconds"]})
            for field, expected_value in (("width", width), ("height", height), ("fps", fps)):
                if expected_value is not None and request.get(field) is not None and int(request[field]) != expected_value:
                    issues.append({"code": f"{field}_mismatch", "severity": "error",
                                   "expected": expected_value, "observed": request[field]})
            if result is None:
                issues.append({"code": "video_result_missing", "severity": "error"})
            elif result.get("status") == "simulated":
                issues.append({"code": "simulated_output_not_visually_inspected", "severity": "warning"})
            elif result.get("status") not in {"success", "succeeded"}:
                issues.append({"code": "video_generation_not_successful", "severity": "error",
                               "observed": result.get("status")})
            if tech_record is None:
                issues.append({"code": "technical_qc_result_missing", "severity": "warning"})
            elif tech_record.get("status") == "failed":
                issues.append({"code": "technical_qc_failed", "severity": "error",
                               "details": tech_record.get("issues", [])})
            elif tech_record.get("status") != "inspected":
                issues.append({"code": "technical_qc_requires_review", "severity": "warning",
                               "observed": tech_record.get("status")})

        check_results = {}
        for check_name, report_map in optional.items():
            if report_map is None:
                check_results[check_name] = {"status": "not_configured"}
                continue
            record = report_map.get(job_id or shot_id)
            if record is None and job_id:
                record = report_map.get(shot_id)
            if record is None:
                check_results[check_name] = {"status": "missing"}
                issues.append({"code": f"{check_name}_result_missing", "severity": "warning"})
            else:
                check_status = record.get("status", "unknown")
                check_results[check_name] = {"status": check_status,
                                             "reason": record.get("reason"),
                                             "issues": record.get("issues", [])}
                if check_status not in {"pass", "inspected", "technical_pass", "success", "succeeded"}:
                    issues.append({"code": f"{check_name}_{check_status}", "severity": "warning",
                                   "details": record.get("issues", [])})

        errors = any(x["severity"] == "error" for x in issues)
        shot_results.append({
            "asset_id": job_id or shot_id, "shot_id": shot_id,
            "scene_id": context["scene_id"], "engine": request_matches[0].get("engine") if request_matches else None,
            "scene_fingerprint": context["continuity_fingerprint"],
            "character_ids": context["character_ids"], "environment_id": context["environment_id"],
            "lighting": context["lighting"], "visual_style": context["visual_style"],
            "color_palette": context["color_palette"],
            "previous_shot_id": context["previous_shot_id"], "next_shot_id": context["next_shot_id"],
            "checks": check_results, "issues": issues,
            "status": "blocked" if errors else ("review" if issues else "pass"),
        })

    extra_jobs = sorted(set(results) - set(requests))
    if extra_jobs:
        raise ValueError(f"video manifest contains results without requests: {extra_jobs}")
    missing_shots = sorted(set(expected_shots) - set(job_by_shot))
    unexpected_shots = sorted({str(x.get("shot_id")) for x in requests.values()} - set(expected_shots))
    scene_boundaries = []
    for scene_id, scene in expected_scenes.items():
        ordered_ids = scene["shot_ids"]
        for index, shot_id in enumerate(ordered_ids[:-1]):
            next_id = ordered_ids[index + 1]
            left, right = expected_shots[shot_id], expected_shots[next_id]
            issues = []
            if left["next_shot_id"] != next_id or right["previous_shot_id"] != shot_id:
                issues.append({"code": "shot_boundary_link_mismatch", "severity": "error"})
            if left["continuity_fingerprint"] != right["continuity_fingerprint"]:
                issues.append({"code": "scene_lock_changed_at_boundary", "severity": "error"})
            scene_boundaries.append({"scene_id": scene_id, "from_shot": shot_id,
                                     "to_shot": next_id, "shared_scene_lock": True,
                                     "status": "blocked" if issues else "pass", "issues": issues})

    blocked = (sum(x["status"] == "blocked" for x in shot_results)
               + sum(x["status"] == "blocked" for x in scene_boundaries)
               + len(missing_shots) + len(unexpected_shots))
    review = sum(x["status"] == "review" for x in shot_results) + sum(x["status"] == "review" for x in scene_boundaries)
    unconfigured = [name for name, report in optional.items() if report is None]
    return {
        "schema_version": "1.0.0", "project_id": project_id,
        "engine": "cross_engine_scene_continuity_qc",
        "decision": "blocked" if blocked else ("review" if review or unconfigured else "pass"),
        "human_approval_required": True,
        "summary": {"shot_count": len(shot_results), "pass_count": sum(x["status"] == "pass" for x in shot_results),
                    "review_count": sum(x["status"] == "review" for x in shot_results),
                    "blocked_count": sum(x["status"] == "blocked" for x in shot_results),
                    "boundary_count": len(scene_boundaries), "boundary_blocked_count": sum(x["status"] == "blocked" for x in scene_boundaries),
                    "missing_shot_count": len(missing_shots), "unexpected_shot_count": len(unexpected_shots)},
        "unconfigured_visual_checks": unconfigured,
        "shots": shot_results, "scene_boundaries": scene_boundaries,
        "coverage": {"missing_shots": missing_shots, "unexpected_shots": unexpected_shots,
                     "request_count": len(requests), "result_count": len(results)},
        "limitations": [
            "Scene IDs, shared character/environment/style/lighting locks, shot order, duration and render metadata are checked deterministically.",
            "Face identity, wardrobe, hairstyle, props and pixel-level lighting comparisons are only checked when their corresponding local analyzer reports are supplied.",
            "OpenCLIP-style similarity is a broad visual signal, not proof of identity or exact wardrobe continuity.",
            "Temporal motion heuristics can flag abrupt changes or static stretches but cannot determine whether a cut is intentional.",
            "A pass never replaces human creative review."
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run cross-engine shot and scene-boundary continuity QC.")
    parser.add_argument("storyboard", type=Path)
    parser.add_argument("continuity_manifest", type=Path)
    parser.add_argument("video_manifest", type=Path)
    parser.add_argument("technical_report", type=Path)
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--fps", type=int)
    parser.add_argument("--temporal-report", type=Path)
    parser.add_argument("--semantic-report", type=Path)
    parser.add_argument("--face-report", type=Path)
    parser.add_argument("--region-report", type=Path)
    parser.add_argument("--film-report", type=Path)
    parser.add_argument("--tracking-report", type=Path)
    parser.add_argument("--fail-on-blocked", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("build/scene_continuity_qc_report.json"))
    args = parser.parse_args()

    def read(path: Path | None) -> dict[str, Any] | None:
        return json.loads(path.read_text(encoding="utf-8")) if path else None

    report = build_scene_continuity_qc(
        read(args.storyboard), read(args.continuity_manifest), read(args.video_manifest),
        read(args.technical_report), width=args.width, height=args.height, fps=args.fps,
        temporal_report=read(args.temporal_report), semantic_report=read(args.semantic_report),
        face_report=read(args.face_report), region_report=read(args.region_report),
        film_report=read(args.film_report), tracking_report=read(args.tracking_report),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = report["summary"]
    print(f"Scene continuity QC: {report['decision']} — {summary['pass_count']} pass, "
          f"{summary['review_count']} review, {summary['blocked_count']} blocked; "
          f"{summary['boundary_count']} scene boundary checks.")

    if args.fail_on_blocked and report["decision"] == "blocked":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
