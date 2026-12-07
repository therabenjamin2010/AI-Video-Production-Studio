"""Controlled, hash-bound shot replacement into an immutable assembly revision."""
from __future__ import annotations
import hashlib, json, re
from datetime import datetime, timezone
from pathlib import Path


def _safe_id(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise ValueError(f"{label} must be a safe identifier")
    return value


def _path(root, relative):
    candidate = Path(relative)
    if candidate.is_absolute():
        raise ValueError("replacement paths must be project-relative")
    result = (root / candidate).resolve()
    if not result.is_relative_to(root.resolve()):
        raise ValueError("replacement path escapes project root")
    return result


def _hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    temp.replace(path)


def prepare_shot_replacement_revision(root, project_id, revision_id, reviewer, accepted_job_ids):
    """Create a separate revised assembly plan; original plan and film remain untouched."""
    root = Path(root).resolve()
    project_id = _safe_id(project_id, "project_id")
    revision_id = _safe_id(revision_id, "revision_id")
    reviewer = str(reviewer).strip()
    if not reviewer:
        raise ValueError("named reviewer is required")
    if not isinstance(accepted_job_ids, list) or not accepted_job_ids:
        raise ValueError("select at least one accepted correction job")
    if len(set(accepted_job_ids)) != len(accepted_job_ids):
        raise ValueError("duplicate correction job selection")
    folder = f"build/scene-to-shot/{project_id}"
    plan_path = _path(root, folder + "/assembly-plan.json")
    handoff_path = _path(root, folder + "/final-film-correction-handoff.json")
    verification_path = _path(root, folder + "/correction-verification-report.json")
    decisions_path = _path(root, folder + "/correction-human-decisions.json")
    jobs_path = _path(root, folder + "/final-film-correction-jobs.json")
    film_path = _path(root, folder + "/final_film.mp4")
    qc_path = _path(root, folder + "/assembly-quality-report.json")
    required = [plan_path, handoff_path, verification_path, decisions_path, jobs_path, film_path, qc_path]
    if not all(path.is_file() for path in required):
        raise ValueError("original assembly, film, QC and completed correction review records are required")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    handoff = json.loads(handoff_path.read_text(encoding="utf-8"))
    verification = json.loads(verification_path.read_text(encoding="utf-8"))
    decisions = json.loads(decisions_path.read_text(encoding="utf-8"))
    jobs = json.loads(jobs_path.read_text(encoding="utf-8"))
    if any(data.get("project_id") != project_id for data in (handoff, verification, decisions, jobs)):
        raise ValueError("correction records belong to another project")
    expected = handoff.get("source_hashes", {})
    for name, path in (("review", _path(root, folder + "/final-film-review.json")),
                       ("assembly_plan", plan_path), ("film", film_path),
                       ("quality_report", qc_path),
                       ("production_package", _path(root, folder + "/production_package.json"))):
        if not path.is_file() or _hash(path) != expected.get(name):
            raise ValueError("original film/review inputs changed; rebuild correction handoff")
    if verification.get("source_handoff_sha256") != _hash(handoff_path):
        raise ValueError("correction verification is stale")
    if verification.get("source_jobs_sha256") != _hash(jobs_path):
        raise ValueError("correction jobs changed after verification")
    if decisions.get("verification_report_sha256") != _hash(verification_path):
        raise ValueError("human decisions do not match the current verification report")
    decision_map = {item["job_id"]: item for item in decisions.get("decisions", [])}
    verified_map = {item["job_id"]: item for item in verification.get("results", [])}
    queue_map = {item["job_id"]: item for item in jobs.get("items", [])}
    revised = json.loads(json.dumps(plan))
    changed = []
    for job_id in accepted_job_ids:
        decision = decision_map.get(job_id)
        candidate = verified_map.get(job_id)
        queue = queue_map.get(job_id)
        if not decision or decision.get("decision") != "accept" or not candidate or not queue:
            raise ValueError("only explicitly accepted and verified correction jobs can replace shots")
        if candidate.get("verification_status") != "review_required":
            raise ValueError("candidate is not technically valid for human acceptance")
        if decision.get("output_sha256") != candidate.get("output_sha256"):
            raise ValueError("accepted candidate hash does not match verification")
        media = _path(root, candidate["output_file"])
        job_record = _path(root, "build/generation-jobs/" + job_id + ".json")
        if not media.is_file() or _hash(media) != candidate["output_sha256"]:
            raise ValueError("candidate media changed after human acceptance")
        if not job_record.is_file() or _hash(job_record) != candidate.get("generation_job_sha256"):
            raise ValueError("generation job changed after verification")
        engine = queue.get("engine")
        segment = next((x for x in revised.get("segments", []) if x.get("shot_id") == candidate.get("shot_id")), None)
        if not segment:
            raise ValueError("accepted candidate shot is not present in the original assembly plan")
        expected_kind = "video" if engine == "video" else "still"
        if segment.get("kind") != expected_kind:
            raise ValueError("candidate media type does not match the original segment type")
        old_path = segment["media_file"]
        old_hash = revised.get("asset_fingerprints", {}).get(old_path)
        new_path = str(media.relative_to(root))
        segment["media_file"] = new_path
        revised.setdefault("asset_fingerprints", {}).pop(old_path, None)
        revised["asset_fingerprints"][new_path] = _hash(media)
        changed.append({"shot_id": segment["shot_id"], "job_id": job_id,
            "engine": engine, "previous_media_file": old_path,
            "previous_media_sha256": old_hash, "replacement_media_file": new_path,
            "replacement_media_sha256": _hash(media)})
    revised["revision"] = {"revision_id": revision_id, "parent_plan_sha256": _hash(plan_path),
        "created_at": datetime.now(timezone.utc).isoformat(), "reviewer": reviewer,
        "replacements": changed, "source_decisions_sha256": _hash(decisions_path)}
    revised["rendered"] = False
    revised["status"] = "ready_for_review"
    out = _path(root, folder + f"/assembly-revisions/{revision_id}/assembly-plan.json")
    if out.exists():
        raise ValueError("revision_id already exists")
    _write(out, revised)
    return {"status": "revision_ready_for_review", "plan_file": str(out.relative_to(root)),
        "revision_id": revision_id, "replacement_count": len(changed),
        "replacements": changed, "original_plan_unchanged": _hash(plan_path) == expected["assembly_plan"],
        "message": "A separate revision plan was created. No film was overwritten or rendered."}


def prepare_revision_render_approval(root, project_id, revision_id, reviewer, approval_id):
    root = Path(root).resolve()
    project_id = _safe_id(project_id, "project_id")
    revision_id = _safe_id(revision_id, "revision_id")
    approval_id = _safe_id(approval_id, "approval_id")
    reviewer = str(reviewer).strip()
    if not reviewer:
        raise ValueError("named reviewer is required")
    plan_path = _path(root, f"build/scene-to-shot/{project_id}/assembly-revisions/{revision_id}/assembly-plan.json")
    approval_path = _path(root, f"approvals/film-assembly-revisions/{approval_id}.json")
    if not plan_path.is_file():
        raise ValueError("replacement revision plan does not exist")
    if approval_path.exists():
        raise ValueError("approval_id has already been used")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if plan.get("project_id") != project_id or not plan.get("revision", {}).get("replacements"):
        raise ValueError("revision plan identity or replacement list is invalid")
    for relative, expected in plan.get("asset_fingerprints", {}).items():
        asset = _path(root, relative)
        if not asset.is_file() or _hash(asset) != expected:
            raise ValueError("revision input changed; rebuild and review the revision")
    _write(approval_path, {"approval_id": approval_id, "project_id": project_id,
        "revision_id": revision_id, "reviewer": reviewer, "plan_file": str(plan_path.relative_to(root)),
        "plan_sha256": _hash(plan_path), "approved": True, "execution_status": "unused"})
    return {"status": "approved_for_revision_render", "approval_file": str(approval_path.relative_to(root)),
        "reviewer": reviewer, "message": "One-use approval prepared; render is a separate action."}
