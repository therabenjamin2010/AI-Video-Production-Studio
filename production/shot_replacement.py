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
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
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

def render_approved_revision(root, project_id, revision_id, approval_file, reviewer,
                             ffmpeg="ffmpeg", ffprobe="ffprobe"):
    """Render a replacement revision to its own file and QC report; never overwrite the original."""
    import subprocess
    from audio.mixer import render_timeline
    from production.assembly import build_srt
    from quality.assembly_quality import audit_assembled_film
    root = Path(root).resolve()
    project_id = _safe_id(project_id, "project_id")
    revision_id = _safe_id(revision_id, "revision_id")
    approval_path = _path(root, approval_file)
    plan_path = _path(root, f"build/scene-to-shot/{project_id}/assembly-revisions/{revision_id}/assembly-plan.json")
    if not approval_path.is_file() or not plan_path.is_file():
        raise ValueError("revision approval or plan does not exist")
    approval = json.loads(approval_path.read_text())
    if approval.get("execution_status") != "unused" or approval.get("approved") is not True:
        raise ValueError("revision approval is unavailable or already consumed")
    if approval.get("project_id") != project_id or approval.get("revision_id") != revision_id or approval.get("reviewer") != str(reviewer).strip():
        raise ValueError("revision, project or reviewer does not match approval")
    if _hash(plan_path) != approval.get("plan_sha256"):
        raise ValueError("revision plan changed after approval")
    plan = json.loads(plan_path.read_text())
    for relative, expected in plan.get("asset_fingerprints", {}).items():
        asset = _path(root, relative)
        if not asset.is_file() or _hash(asset) != expected:
            raise ValueError("revision media changed after approval; rebuild and approve again")
    approval["execution_status"] = "attempt_started"
    _write(approval_path, approval)
    output = plan_path.parent / "final_film.mp4"
    quality_path = plan_path.parent / "assembly-quality-report.json"
    generated_audio = None
    generated_subtitles = None
    try:
        timeline = plan.get("audio_timeline")
        if timeline:
            runtime = json.loads(json.dumps(timeline))
            for event in runtime.get("events", []):
                if event.get("audio_file"):
                    event["audio_file"] = str(_path(root, event["audio_file"]))
            if any(e.get("audio_file") and e.get("status") != "unmatched" for e in runtime.get("events", [])):
                generated_audio = plan_path.parent / "final_audio.wav"
                render_timeline(runtime, generated_audio, strict_assets=True)
            if plan.get("generate_subtitles"):
                subtitle_text = build_srt(runtime)
                if subtitle_text.strip():
                    generated_subtitles = plan_path.parent / "final_film.srt"
                    generated_subtitles.write_text(subtitle_text, encoding="utf-8")
        inputs, filters, labels = [], [], []
        for index, segment in enumerate(plan["segments"]):
            media = _path(root, segment["media_file"])
            if not media.is_file():
                raise ValueError("revision segment media is missing")
            if segment["kind"] == "still":
                inputs.extend(["-loop", "1", "-t", str(segment["duration_seconds"]), "-i", str(media)])
            else:
                inputs.extend(["-i", str(media)])
            duration = float(segment["duration_seconds"])
            label = f"v{index}"
            filters.append(f"[{index}:v]trim=duration={duration:.3f},setpts=PTS-STARTPTS,scale={plan['canvas']['width']}:{plan['canvas']['height']}:force_original_aspect_ratio=decrease,pad={plan['canvas']['width']}:{plan['canvas']['height']}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={plan['canvas']['fps']},format=yuv420p[{label}]")
            labels.append(f"[{label}]")
        filters.append(f"{''.join(labels)}concat=n={len(labels)}:v=1:a=0[vout]")
        command = [ffmpeg, "-y", *inputs]
        next_input = len(plan["segments"])
        audio = plan.get("audio_file") or (str(generated_audio) if generated_audio else None)
        subtitles = plan.get("subtitle_file") or (str(generated_subtitles) if generated_subtitles else None)
        if audio:
            command.extend(["-i", str(_path(root, audio))])
        if subtitles:
            command.extend(["-i", str(_path(root, subtitles))])
        command.extend(["-filter_complex", ";".join(filters), "-map", "[vout]"])
        if audio:
            command.extend(["-map", f"{next_input}:a:0", "-af", "apad", "-c:a", "aac", "-b:a", "192k"])
        else:
            command.append("-an")
        if subtitles:
            command.extend(["-map", f"{next_input + (1 if audio else 0)}:s:0", "-c:s", "mov_text"])
        command.extend(["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r",
                        str(plan["canvas"]["fps"]), "-t", f"{plan['duration_seconds']:.3f}",
                        "-movflags", "+faststart", str(output)])
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode or not output.is_file() or output.stat().st_size == 0:
            raise RuntimeError(f"revision FFmpeg assembly failed: {result.stderr[-1500:]}")
        audit_plan = dict(plan)
        audit_plan["audio_file"] = str(generated_audio.relative_to(root)) if generated_audio else plan.get("audio_file")
        audit_plan["subtitle_file"] = str(generated_subtitles.relative_to(root)) if generated_subtitles else plan.get("subtitle_file")
        quality = audit_assembled_film(root, project_id, audit_plan, output, ffprobe, ffmpeg,
            plan.get("continuity_observations_file"), str(quality_path.relative_to(root)))
        approval["execution_status"] = "consumed"
        _write(approval_path, approval)
        return {"status": "rendered", "output_file": str(output.relative_to(root)),
            "quality_report_file": str(quality_path.relative_to(root)), "quality_status": quality["status"],
            "quality_summary": quality["summary"], "quality_issues": quality["issues"],
            "original_film_preserved": True, "segment_count": len(plan["segments"])}
    except Exception as exc:
        approval["execution_status"] = "attempt_failed_consumed"
        approval["error"] = str(exc)[:2000]
        _write(approval_path, approval)
        raise
