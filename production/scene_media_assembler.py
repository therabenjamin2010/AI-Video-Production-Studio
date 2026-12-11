"""Build and human-gate a film timeline from completed scene generation jobs."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from production.assembly import build_srt
from audio.timeline import build_audio_timeline
from audio.mixer import render_timeline
from quality.assembly_quality import audit_assembled_film
from quality.film_continuity import audit_film_continuity


def _safe_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise ValueError("project_id must use 1-64 safe letters, numbers, underscores or hyphens")
    return value


def _inside(root: Path, value: str, label: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute():
        raise ValueError(f"{label} must be project-relative")
    path = (root / candidate).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"{label} escapes the project root")
    return path


def _media_path(root: Path, value: str, label: str) -> Path:
    candidate = Path(value)
    path = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"{label} escapes the project root")
    return path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


def _probe(path: Path, ffprobe: str) -> dict[str, Any]:
    result = subprocess.run([ffprobe, "-v", "error", "-show_streams", "-show_format",
        "-of", "json", str(path)], capture_output=True, text=True, check=False)
    if result.returncode:
        raise ValueError(f"FFprobe could not inspect {path.name}: {result.stderr[-500:]}")
    data = json.loads(result.stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        raise ValueError(f"{path.name} has no video stream")
    raw_duration = (data.get("format") or {}).get("duration") or video.get("duration") or 0
    try:
        duration = float(raw_duration)
    except (TypeError, ValueError):
        duration = 0.0
    if duration <= 0 and path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
        raise ValueError(f"{path.name} has no measurable duration")
    return {"duration_seconds": duration, "width": video.get("width"),
            "height": video.get("height"), "fps": video.get("avg_frame_rate"),
            "has_audio": any(s.get("codec_type") == "audio" for s in streams)}


def build_scene_assembly_plan(root: str | Path, payload: dict[str, Any],
                              ffprobe: str = "ffprobe") -> dict[str, Any]:
    """Resolve completed local shot outputs into an ordered, inspectable edit plan."""
    root = Path(root).resolve()
    project_id = _safe_id(payload.get("project_id", ""))
    package_path = _inside(root, f"build/scene-to-shot/{project_id}/production_package.json", "package")
    if not package_path.is_file():
        raise ValueError("scene-to-shot production package does not exist")
    package = json.loads(package_path.read_text(encoding="utf-8"))
    if package.get("project", {}).get("project_id") != project_id:
        raise ValueError("production package project identity does not match")
    mode = payload.get("mode", "video_only")
    if mode not in {"video_only", "video_with_stills"}:
        raise ValueError("mode must be video_only or video_with_stills")
    width = int(payload.get("width", package["project"]["canvas"]["video"]["width"]))
    height = int(payload.get("height", package["project"]["canvas"]["video"]["height"]))
    fps = int(payload.get("fps", package["project"].get("fps", 24)))
    if width < 64 or height < 64 or width % 2 or height % 2 or not 1 <= fps <= 120:
        raise ValueError("output dimensions must be even and >=64; fps must be 1-120")
    jobs_dir = _inside(root, "build/generation-jobs", "generation jobs directory")
    jobs = {}
    if jobs_dir.is_dir():
        for file in jobs_dir.glob("*.json"):
            try:
                record = json.loads(file.read_text(encoding="utf-8"))
                if record.get("project_id") == project_id and record.get("shot_id"):
                    current = jobs.get(record["shot_id"], {})
                    if record.get("engine") == "video" or not current:
                        jobs.setdefault(record["shot_id"], {})[record.get("engine")] = record
            except (OSError, json.JSONDecodeError):
                continue
    # Merge localized manifest paths with job records for final-film assembly.
    localized_video_by_job = {}
    local_manifest_path = root / "video_manifest_local.json"
    if local_manifest_path.is_file():
        try:
            local_manifest = json.loads(local_manifest_path.read_text(encoding="utf-8"))
            for item in local_manifest.get("results", []):
                if not isinstance(item, dict) or not item.get("job_id"):
                    continue
                uri = item.get("output_uri")
                if item.get("downloaded_locally") and isinstance(uri, str) and not uri.startswith(("http://", "https://")):
                    localized_video_by_job[item["job_id"]] = uri
        except (OSError, json.JSONDecodeError):
            localized_video_by_job = {}

    shots = sorted(package.get("shots", []), key=lambda s: (
        next((i for i, sc in enumerate(package.get("scenes", [])) if sc.get("scene_id") == s.get("scene_id")), 999999),
        s.get("order", 0)))
    qc_report_file = payload.get("video_qc_report_file")
    qc_by_job = {}
    if qc_report_file:
        qc_path = _inside(root, qc_report_file, "video_qc_report_file")
        if not qc_path.is_file():
            raise ValueError("video_qc_report_file does not exist")
        qc_report = json.loads(qc_path.read_text(encoding="utf-8"))
        if qc_report.get("project_id") not in (None, project_id):
            raise ValueError("video QC report belongs to a different project")
        for asset in qc_report.get("assets", []):
            if asset.get("asset_id"):
                qc_by_job[asset["asset_id"]] = asset

    segments, missing = [], []
    for shot in shots:
        shot_id = shot.get("shot_id")
        available = jobs.get(shot_id, {})
        chosen = None
        video = available.get("video")
        if video and video.get("status") == "succeeded":
            job_id = video.get("job_id")
            qc = qc_by_job.get(job_id) if qc_report_file else None
            if qc_report_file and (not qc or qc.get("status") != "inspected" or
                    any(issue.get("severity") == "error" for issue in qc.get("issues", []))):
                missing.append({"shot_id": shot_id, "scene_id": shot.get("scene_id"),
                    "video_status": "succeeded", "error": "video did not pass the supplied FFprobe QC report",
                    "qc_status": (qc or {}).get("status", "not_in_report")})
                video = None
            else:
                local = (video.get("result") or {}).get("local_output")
                if isinstance(local, dict):
                    local = local.get("path")
                if not local:
                    local = localized_video_by_job.get(job_id)
                if local:
                    chosen = ("video", local)
        if chosen is None and mode == "video_with_stills":
            image = available.get("image")
            if image and image.get("status") == "succeeded":
                local = (image.get("result") or {}).get("local_output") or {}
                local = local.get("path") if isinstance(local, dict) else local
                if local:
                    chosen = ("still", local)
        if chosen is None:
            if not any(item.get("shot_id") == shot_id for item in missing):
                missing.append({"shot_id": shot_id, "scene_id": shot.get("scene_id"),
                                "video_status": (video or {}).get("status", "not_prepared"),
                                "image_status": (available.get("image") or {}).get("status", "not_prepared")})
            continue
        kind, relative = chosen
        media = _media_path(root, str(relative), f"{kind} output for {shot_id}")
        if not media.is_file() or media.stat().st_size == 0:
            missing.append({"shot_id": shot_id, "scene_id": shot.get("scene_id"), "error": "output file missing or empty"})
            continue
        details = _probe(media, ffprobe)
        duration = float(shot.get("duration_seconds", 0))
        if duration <= 0:
            raise ValueError(f"shot {shot_id} has invalid planned duration")
        if kind == "video":
            qc_issues = []
            if int(details.get("width") or 0) < int(payload.get("min_width", 640)):
                qc_issues.append("resolution_width_below_minimum")
            if int(details.get("height") or 0) < int(payload.get("min_height", 360)):
                qc_issues.append("resolution_height_below_minimum")
            rate = str(details.get("fps") or "0/0")
            try:
                numerator, denominator = rate.split("/", 1)
                fps_value = float(numerator) / float(denominator)
            except (ValueError, ZeroDivisionError):
                fps_value = 0.0
            if fps_value <= 0:
                qc_issues.append("invalid_frame_rate")
            if details["duration_seconds"] + 0.05 < duration:
                qc_issues.append("clip_shorter_than_planned_duration")
            if qc_issues:
                missing.append({"shot_id": shot_id, "scene_id": shot.get("scene_id"),
                    "error": "video failed assembly technical QC", "qc_issues": qc_issues,
                    "available_seconds": details["duration_seconds"], "planned_seconds": duration})
                continue
        segments.append({"shot_id": shot_id, "scene_id": shot.get("scene_id"),
            "order": shot.get("order", 0), "kind": kind, "media_file": str(media.relative_to(root)),
            "duration_seconds": duration, "source_duration_seconds": details["duration_seconds"],
            "probe": details, "technical_qc": {"status": "passed" if kind == "video" else "not_applicable",
                "checks": ["video_stream", "minimum_resolution", "frame_rate", "planned_duration"] if kind == "video" else []}})
    audio_manifest_file = payload.get("audio_manifest_file")
    sound_design_plan_file = payload.get("sound_design_plan_file")
    audio_timeline = None
    if audio_manifest_file or sound_design_plan_file:
        audio_manifest = {}
        sound_plan = None
        if audio_manifest_file:
            manifest_path = _inside(root, audio_manifest_file, "audio_manifest_file")
            if not manifest_path.is_file():
                raise ValueError("audio_manifest_file does not exist")
            audio_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if sound_design_plan_file:
            sound_path = _inside(root, sound_design_plan_file, "sound_design_plan_file")
            if not sound_path.is_file():
                raise ValueError("sound_design_plan_file does not exist")
            sound_plan = json.loads(sound_path.read_text(encoding="utf-8"))
        audio_timeline = build_audio_timeline(package.get("scenes", []), shots,
                                              audio_manifest, sound_design_plan=sound_plan)
        for event in audio_timeline.get("events", []):
            if event.get("audio_file"):
                media_audio = _media_path(root, str(event["audio_file"]), "audio event")
                if not media_audio.is_file() or media_audio.stat().st_size == 0:
                    raise ValueError(f"audio event file is missing or empty: {event.get('event_id')}")
                event["audio_file"] = str(media_audio.relative_to(root))
    audio_file = payload.get("audio_file")
    if audio_file and audio_timeline:
        raise ValueError("choose either audio_file or audio manifests/sound design plan, not both")
    if audio_file:
        audio = _inside(root, audio_file, "audio_file")
        if not audio.is_file() or audio.stat().st_size == 0:
            raise ValueError("audio_file does not exist or is empty")
        audio_file = str(audio.relative_to(root))
    subtitle_file = payload.get("subtitle_file")
    if subtitle_file:
        subtitle = _inside(root, subtitle_file, "subtitle_file")
        if not subtitle.is_file() or subtitle.stat().st_size == 0:
            raise ValueError("subtitle_file does not exist or is empty")
        subtitle_file = str(subtitle.relative_to(root))
    continuity_file = payload.get("continuity_observations_file")
    if continuity_file:
        continuity_path = _inside(root, continuity_file, "continuity_observations_file")
        if not continuity_path.is_file():
            raise ValueError("continuity observations file does not exist")
        try:
            audit_film_continuity(json.loads(continuity_path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"continuity observations are invalid: {exc}") from exc
        continuity_file = str(continuity_path.relative_to(root))
    fingerprint_paths = {s["media_file"] for s in segments}
    if audio_file:
        fingerprint_paths.add(audio_file)
    if subtitle_file:
        fingerprint_paths.add(subtitle_file)
    if continuity_file:
        fingerprint_paths.add(continuity_file)
    if qc_report_file:
        fingerprint_paths.add(qc_report_file)
    if audio_timeline:
        fingerprint_paths.update(event["audio_file"] for event in audio_timeline.get("events", [])
                                 if event.get("audio_file"))
    asset_fingerprints = {}
    for relative in sorted(fingerprint_paths):
        asset_path = _inside(root, relative, "assembly input asset")
        if not asset_path.is_file():
            raise ValueError(f"assembly input asset disappeared: {relative}")
        asset_fingerprints[relative] = _sha256(asset_path)
    total = sum(s["duration_seconds"] for s in segments)
    status = "ready_for_review" if segments and not missing else ("incomplete" if missing else "blocked")
    plan = {"schema_version": "1.0.0", "project_id": project_id, "mode": mode,
        "canvas": {"width": width, "height": height, "fps": fps},
        "segments": segments, "missing_shots": missing, "video_qc_report_file": qc_report_file, "audio_file": audio_file,
        "subtitle_file": subtitle_file, "audio_timeline": audio_timeline,
        "continuity_observations_file": continuity_file,
        "asset_fingerprints": asset_fingerprints,
        "generate_subtitles": bool(payload.get("generate_subtitles", True)),
        "duration_seconds": round(total, 3),
        "summary": {"planned_shots": len(shots), "included_segments": len(segments),
                    "missing_shots": len(missing), "technical_qc_passed": sum(s.get("technical_qc", {}).get("status") == "passed" for s in segments), "still_placeholders": sum(s["kind"] == "still" for s in segments)},
        "status": status, "rendered": False, "human_approval_required": True}
    out = _inside(root, f"build/scene-to-shot/{project_id}/assembly-plan.json", "assembly plan")
    _write(out, plan)
    return {"status": status, "plan_file": str(out.relative_to(root)), "plan": plan,
            "message": "Assembly plan saved. No media was rendered."}


def prepare_assembly_approval(root: str | Path, project_id: str, reviewer: str,
                              approval_id: str) -> dict[str, Any]:
    root = Path(root).resolve()
    project_id = _safe_id(project_id)
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("reviewer name is required")
    if not isinstance(approval_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", approval_id):
        raise ValueError("approval_id must be a safe unique identifier")
    plan_path = _inside(root, f"build/scene-to-shot/{project_id}/assembly-plan.json", "assembly plan")
    if not plan_path.is_file():
        raise ValueError("build an assembly plan first")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if plan.get("status") != "ready_for_review" or plan.get("missing_shots"):
        raise ValueError("assembly plan is incomplete; every shot must have a valid media asset")
    approval_path = _inside(root, f"approvals/film-assembly/{approval_id}.json", "approval")
    if approval_path.exists():
        raise ValueError("approval_id has already been used")
    fingerprint = hashlib.sha256(plan_path.read_bytes()).hexdigest()
    approval = {"approval_id": approval_id, "project_id": project_id, "reviewer": reviewer.strip(),
        "plan_sha256": fingerprint, "approved": True, "execution_status": "unused"}
    _write(approval_path, approval)
    return {"status": "approved_for_render", "approval_file": str(approval_path.relative_to(root)),
            "reviewer": reviewer.strip(), "message": "One-use approval prepared. Rendering remains a separate action."}


def render_approved_assembly(root: str | Path, project_id: str, approval_file: str,
                             reviewer: str, ffmpeg: str = "ffmpeg",
                             ffprobe: str = "ffprobe") -> dict[str, Any]:
    root = Path(root).resolve()
    project_id = _safe_id(project_id)
    approval_path = _inside(root, approval_file, "approval_file")
    plan_path = _inside(root, f"build/scene-to-shot/{project_id}/assembly-plan.json", "assembly plan")
    if not approval_path.is_file() or not plan_path.is_file():
        raise ValueError("approval or assembly plan does not exist")
    approval = json.loads(approval_path.read_text(encoding="utf-8"))
    plan_bytes = plan_path.read_bytes()
    if approval.get("approved") is not True or approval.get("execution_status") != "unused":
        raise ValueError("assembly approval is not available or has already been consumed")
    if approval.get("project_id") != project_id or approval.get("reviewer") != reviewer.strip():
        raise ValueError("project or reviewer does not match the approval")
    if hashlib.sha256(plan_bytes).hexdigest() != approval.get("plan_sha256"):
        raise ValueError("assembly plan changed after approval; review and approve again")
    plan = json.loads(plan_bytes)
    if plan.get("status") != "ready_for_review" or plan.get("missing_shots"):
        raise ValueError("assembly plan is not complete")
    for relative, expected_hash in plan.get("asset_fingerprints", {}).items():
        source = _inside(root, relative, "approved assembly input")
        if not source.is_file() or _sha256(source) != expected_hash:
            raise ValueError(f"assembly input changed after review: {relative}; rebuild the plan and approve again")
    approval["execution_status"] = "attempt_started"
    _write(approval_path, approval)
    segments = plan["segments"]
    generated_audio = None
    generated_subtitles = None
    timeline = plan.get("audio_timeline")
    if timeline:
        runtime_timeline = json.loads(json.dumps(timeline))
        for event in runtime_timeline.get("events", []):
            if event.get("audio_file"):
                event["audio_file"] = str(_media_path(root, event["audio_file"], "audio event"))
        if any(event.get("audio_file") and event.get("status") != "unmatched"
               for event in runtime_timeline.get("events", [])):
            generated_audio = _inside(root, f"build/scene-to-shot/{project_id}/final_audio.wav", "audio mix")
            mix_result = render_timeline(runtime_timeline, generated_audio, strict_assets=True)
        if plan.get("generate_subtitles"):
            subtitle_text = build_srt(runtime_timeline)
            if subtitle_text.strip():
                generated_subtitles = _inside(root, f"build/scene-to-shot/{project_id}/final_film.srt", "generated subtitles")
                generated_subtitles.parent.mkdir(parents=True, exist_ok=True)
                generated_subtitles.write_text(subtitle_text, encoding="utf-8")
    inputs, filters, labels = [], [], []
    for i, segment in enumerate(segments):
        path = _inside(root, segment["media_file"], "segment media")
        if not path.is_file():
            raise ValueError(f"segment media disappeared: {segment['shot_id']}")
        if segment["kind"] == "still":
            inputs.extend(["-loop", "1", "-t", str(segment["duration_seconds"]), "-i", str(path)])
        else:
            inputs.extend(["-i", str(path)])
        label = f"v{i}"
        duration = float(segment["duration_seconds"])
        filters.append(f"[{i}:v]trim=duration={duration:.3f},setpts=PTS-STARTPTS,"
            f"scale={plan['canvas']['width']}:{plan['canvas']['height']}:force_original_aspect_ratio=decrease,"
            f"pad={plan['canvas']['width']}:{plan['canvas']['height']}:(ow-iw)/2:(oh-ih)/2,"
            f"setsar=1,fps={plan['canvas']['fps']},format=yuv420p[{label}]")
        labels.append(f"[{label}]")
    filters.append(f"{''.join(labels)}concat=n={len(labels)}:v=1:a=0[vout]")
    command = [ffmpeg, "-y", *inputs]
    next_input = len(segments)
    audio = plan.get("audio_file") or (str(generated_audio) if generated_audio else None)
    subtitles = plan.get("subtitle_file") or (str(generated_subtitles) if generated_subtitles else None)
    if audio:
        command.extend(["-i", str(_media_path(root, audio, "audio_file"))])
    if subtitles:
        command.extend(["-i", str(_media_path(root, subtitles, "subtitle_file"))])
    command.extend(["-filter_complex", ";".join(filters), "-map", "[vout]"])
    if audio:
        command.extend(["-map", f"{next_input}:a:0", "-af", f"apad,atrim=duration={float(plan.get('duration_seconds', 0)):.3f},asetpts=PTS-STARTPTS", "-c:a", "aac", "-b:a", "192k"])
    else:
        command.append("-an")
    if subtitles:
        index = next_input + (1 if audio else 0)
        command.extend(["-map", f"{index}:s:0", "-c:s", "mov_text"])
    output = _inside(root, f"build/scene-to-shot/{project_id}/final_film.mp4", "film output")
    command.extend(["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r",
        str(plan["canvas"]["fps"]), "-t", f"{plan['duration_seconds']:.3f}", "-movflags", "+faststart", str(output)])
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode or not output.is_file() or output.stat().st_size == 0:
            raise RuntimeError(f"FFmpeg assembly failed ({result.returncode}): {result.stderr[-2000:]}")
        audit_plan = dict(plan)
        audit_plan["audio_file"] = (str(generated_audio.relative_to(root)) if generated_audio else plan.get("audio_file"))
        audit_plan["subtitle_file"] = (str(generated_subtitles.relative_to(root)) if generated_subtitles else plan.get("subtitle_file"))
        quality = audit_assembled_film(root, project_id, audit_plan, output, ffprobe, ffmpeg,
            plan.get("continuity_observations_file"))
        approval["execution_status"] = "consumed"
        _write(approval_path, approval)
        return {"status": "rendered", "quality_status": quality["status"],
            "quality_report_file": quality["report_file"], "quality_summary": quality["summary"],
            "quality_issues": quality["issues"], "output_file": str(output.relative_to(root)),
            "size_bytes": output.stat().st_size, "duration_seconds": plan["duration_seconds"],
            "segment_count": len(segments), "audio_mix_file": str(generated_audio.relative_to(root)) if generated_audio else audio,
            "subtitle_file": str(generated_subtitles.relative_to(root)) if generated_subtitles else subtitles,
            "audio_status": "mixed" if generated_audio or audio else "silent_picture_only",
            "audio_note": None if generated_audio or audio else "No rendered dialogue, effects or music were attached; this is a picture-only film.",
            "command": command}
    except Exception as exc:
        approval["execution_status"] = "attempt_failed_consumed"
        approval["error"] = str(exc)[:2000]
        _write(approval_path, approval)
        raise
