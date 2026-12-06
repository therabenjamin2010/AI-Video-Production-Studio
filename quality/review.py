"""Combine technical QC and optional semantic checks into a human-gated review package."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any

def build_review_package(manifest: dict[str, Any], qc_report: dict[str, Any],
                         semantic_report: dict[str, Any] | None = None,
                         attempts_by_asset: dict[str, int] | None = None,
                         max_attempts: int = 2,
                         face_report: dict[str, Any] | None = None,
                         sequence_report: dict[str, Any] | None = None) -> dict[str, Any]:
    if max_attempts < 0:
        raise ValueError("max_attempts cannot be negative")
    results = manifest.get("results")
    requests = manifest.get("requests")
    qc_assets = qc_report.get("assets")
    if not isinstance(results, list) or not isinstance(requests, list) or not isinstance(qc_assets, list):
        raise ValueError("manifest needs results and requests lists; QC report needs assets list")
    request_map = {(x.get("asset_id") or x.get("job_id")): x for x in requests if isinstance(x, dict) and (x.get("asset_id") or x.get("job_id"))}
    qc_map = {(x.get("asset_id") or x.get("job_id")): x for x in qc_assets if isinstance(x, dict) and (x.get("asset_id") or x.get("job_id"))}
    sem_map = {}
    if semantic_report is not None:
        sem_results = semantic_report.get("results")
        if not isinstance(sem_results, list):
            raise ValueError("semantic report must contain a results list")
        sem_map = {x.get("asset_id"): x for x in sem_results if isinstance(x, dict) and x.get("asset_id")}
    face_map = {}
    if face_report is not None:
        face_results = face_report.get("results")
        if not isinstance(face_results, list):
            raise ValueError("face report must contain a results list")
        face_map = {x.get("asset_id"): x for x in face_results
                    if isinstance(x, dict) and x.get("asset_id")}
    sequence_map = {}
    if sequence_report is not None:
        sequence_results = sequence_report.get("shots")
        if not isinstance(sequence_results, list):
            raise ValueError("sequence report must contain a shots list")
        sequence_map = {x.get("shot_id"): x for x in sequence_results
                        if isinstance(x, dict) and x.get("shot_id")}
    attempts_by_asset = attempts_by_asset or {}
    assets, queue = [], []
    for result in results:
        if not isinstance(result, dict):
            raise ValueError("each generation result must be an object")
        asset_id = result.get("asset_id") or result.get("job_id")
        if not asset_id:
            raise ValueError("each generation result needs asset_id or job_id")
        qc = qc_map.get(asset_id, {})
        sem = sem_map.get(asset_id)
        face = face_map.get(asset_id)
        shot_id = request_map.get(asset_id, {}).get("shot_id")
        sequence = sequence_map.get(shot_id) if shot_id else None
        reasons = []
        if result.get("status") not in {"success", "succeeded"}:
            status = "blocked"
            reasons.append("generation_not_successful")
        elif qc.get("status") == "failed":
            status = "failed"
            reasons.extend(x.get("code", "technical_qc_error") for x in qc.get("issues", []) if x.get("severity") == "error")
        elif qc.get("status") != "inspected":
            status = "review"
            reasons.append("technical_qc_not_fully_inspected")
        elif semantic_report is not None and (sem is None or sem.get("status") != "pass"):
            status = "review"
            reasons.append(sem.get("reason", "semantic_check_not_passed") if sem else "semantic_result_missing")
        elif face_report is not None and (face is None or face.get("status") != "pass"):
            status = "review"
            reasons.append(face.get("reason", "face_appearance_check_not_passed") if face else "face_appearance_result_missing")
        elif sequence_report is not None and (sequence is None or sequence.get("status") != "pass"):
            status = "review"
            reasons.extend(sequence.get("reason_codes", []) or ["sequence_continuity_result_missing_or_not_passed"] if sequence else ["sequence_continuity_result_missing"])
        elif qc.get("status") == "review":
            status = "review"
            reasons.append("technical_qc_warning")
        else:
            status = "technical_pass" if semantic_report is None else "pass"
        record = {"asset_id": asset_id, "status": status, "output_uri": result.get("output_uri"),
                  "technical_qc_status": qc.get("status", "missing"),
                  "semantic_status": sem.get("status") if sem else ("not_run" if semantic_report is None else "missing"),
                  "face_appearance_status": face.get("status") if face else ("not_run" if face_report is None else "missing"),
                  "sequence_continuity_status": sequence.get("status") if sequence else ("not_run" if sequence_report is None else "missing"),
                  "shot_id": shot_id, "reasons": reasons}
        assets.append(record)
        if status in {"failed", "review", "blocked"}:
            used = int(attempts_by_asset.get(asset_id, 0))
            request = request_map.get(asset_id)
            entry = {"asset_id": asset_id, "status": "queued_for_human_approval",
                     "attempts_used": used, "max_attempts": max_attempts,
                     "attempts_remaining": max(0, max_attempts-used),
                     "reason_codes": reasons, "original_output_uri": result.get("output_uri"),
                     "regeneration_request": request}
            if used >= max_attempts:
                entry["status"] = "retry_limit_reached"
            elif request is None:
                entry["status"] = "cannot_regenerate_missing_original_request"
            elif result.get("status") not in {"success", "succeeded"}:
                entry["status"] = "generation_failure_requires_operator_review"
            queue.append(entry)
    return {"schema_version":"1.0.0", "project_id":manifest.get("project_id"),
            "decision_policy":"human_approval_required", "automatic_regeneration_performed":False,
            "semantic_check_enabled":semantic_report is not None,
            "face_appearance_check_enabled":face_report is not None,
            "sequence_continuity_check_enabled":sequence_report is not None,
            "summary":{"asset_count":len(assets),
                       "pass_count":sum(x["status"]=="pass" for x in assets),
                       "technical_pass_count":sum(x["status"]=="technical_pass" for x in assets),
                       "review_count":sum(x["status"]=="review" for x in assets),
                       "failed_count":sum(x["status"]=="failed" for x in assets),
                       "blocked_count":sum(x["status"]=="blocked" for x in assets),
                       "regeneration_queue_count":len(queue)},
            "assets":assets,"regeneration_queue":queue,
            "limitations":["Semantic similarity is a broad feature signal, not identity verification.",
                           "Face appearance similarity is an assistive signal, not proof of identity; human review is mandatory.",
                           "Regeneration requests preserve the original request; an operator must approve and execute them.",
                           "No automatic retry or regeneration is performed by this review stage."]}

def main() -> None:
    parser=argparse.ArgumentParser(description="Combine visual QC and semantic reports into a human-gated review queue.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("qc_report", type=Path)
    parser.add_argument("--semantic-report", type=Path)
    parser.add_argument("--face-report", type=Path, help="Optional local face-appearance comparison report")
    parser.add_argument("--sequence-report", type=Path, help="Optional sequence character/prop continuity report")
    parser.add_argument("--attempts", type=Path, help="Optional JSON object mapping asset IDs to attempts already used.")
    parser.add_argument("--max-attempts", type=int, default=2)
    parser.add_argument("--output", type=Path, default=Path("build/visual_review_package.json"))
    args=parser.parse_args()
    manifest=json.loads(args.manifest.read_text(encoding="utf-8"))
    qc=json.loads(args.qc_report.read_text(encoding="utf-8"))
    semantic=json.loads(args.semantic_report.read_text(encoding="utf-8")) if args.semantic_report else None
    face=json.loads(args.face_report.read_text(encoding="utf-8")) if args.face_report else None
    sequence=json.loads(args.sequence_report.read_text(encoding="utf-8")) if args.sequence_report else None
    attempts=json.loads(args.attempts.read_text(encoding="utf-8")) if args.attempts else {}
    report=build_review_package(manifest,qc,semantic,attempts,args.max_attempts,face,sequence)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"Reviewed {report['summary']['asset_count']} assets; {report['summary']['regeneration_queue_count']} queued for approval.")

if __name__=="__main__":
    main()
