"""Import normalized OpenVideoStudio output into the review-only production pipeline."""
from __future__ import annotations
import copy
import json
import re
from pathlib import Path
from typing import Any

from production.aspect_ratio import resolve_aspect_ratio
from schema_validation import validate_record


def import_openvideostudio_bundle(root: str | Path, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict) or not isinstance(payload.get("bundle"), dict):
        raise ValueError("request must contain a normalized OpenVideoStudio bundle object")
    bundle = copy.deepcopy(payload["bundle"])
    required = ("project", "script", "scenes", "shots", "characters", "locations", "voice_profiles")
    missing = [key for key in required if key not in bundle]
    if missing:
        raise ValueError("bundle is missing required sections: " + ", ".join(missing))
    project = bundle["project"]
    source_report = bundle.get("report", {})
    if source_report and source_report.get("schema_result", "PASS") != "PASS":
        raise ValueError("source bundle did not pass schema validation")
    source_duration_acceptance = source_report.get("duration_acceptance", "UNKNOWN")
    source_production_readiness = source_report.get("production_readiness", "REVIEW_REQUIRED")
    project_id = str(payload.get("project_id") or project.get("project_id") or "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
        raise ValueError("project_id must use 1-64 safe letters, numbers, underscores or hyphens")
    if project.get("project_id") != project_id:
        raise ValueError("bundle project_id does not match the requested project_id")
    if not bundle["scenes"] or not bundle["shots"]:
        raise ValueError("bundle must contain at least one scene and one shot")

    sections = {
        "project": [project], "script": [bundle["script"]], "scene": bundle["scenes"],
        "shot": bundle["shots"], "character": bundle["characters"],
        "location": bundle["locations"], "voice-profile": bundle["voice_profiles"],
    }
    for schema, records in sections.items():
        for index, record in enumerate(records):
            errors = validate_record(record, schema)
            if errors:
                raise ValueError(f"{schema} record {index} failed validation: " + "; ".join(errors))

    aspect = str(project.get("production", {}).get("aspect_ratio", "9:16"))
    fps = payload.get("fps", 30)
    if not isinstance(fps, int) or isinstance(fps, bool) or not 1 <= fps <= 120:
        raise ValueError("fps must be an integer from 1 to 120")
    canvas = resolve_aspect_ratio({"aspect_ratio": aspect, "fps": fps})
    scenes = sorted(bundle["scenes"], key=lambda x: x["scene_number"])
    shots = sorted(bundle["shots"], key=lambda x: (x["scene_id"], x["order"]))
    scene_ids = {x["scene_id"] for x in scenes}
    if any(x["scene_id"] not in scene_ids for x in shots):
        raise ValueError("every shot must reference a scene included in the bundle")
    if len({x["shot_id"] for x in shots}) != len(shots):
        raise ValueError("shot IDs must be unique")

    cursor, timeline, jobs = 0.0, [], []
    for shot in shots:
        duration = float(shot["duration_seconds"])
        if duration <= 0:
            raise ValueError(f"shot {shot['shot_id']} has a non-positive duration")
        gen = shot["generation"]
        gen.update({
            "image_width": canvas["image"]["width"], "image_height": canvas["image"]["height"],
            "video_width": canvas["video"]["width"], "video_height": canvas["video"]["height"],
            "fps": fps, "frame_count": max(1, round(duration * fps)),
            "image_job_id": shot["shot_id"] + "-image", "video_job_id": shot["shot_id"] + "-video",
        })
        timeline.append({
            "shot_id": shot["shot_id"], "scene_id": shot["scene_id"], "order": shot["order"],
            "start_seconds": round(cursor, 3), "duration_seconds": duration,
            "end_seconds": round(cursor + duration, 3),
            "image_job_id": gen["image_job_id"], "video_job_id": gen["video_job_id"],
        })
        for engine in ("image", "video"):
            jobs.append({
                "job_id": gen[engine + "_job_id"], "engine": engine,
                "shot_id": shot["shot_id"], "scene_id": shot["scene_id"],
                "status": "planned_not_submitted",
                "prompt": gen["image_prompt" if engine == "image" else "video_prompt"],
                "negative_prompt": gen.get("negative_prompt", ""),
                "width": canvas[engine]["width"], "height": canvas[engine]["height"],
                "fps": fps, "duration_seconds": duration,
                "reference_asset_ids": gen.get("reference_asset_ids", []),
                "requires_human_review": True,
                "execution_note": "Imported from OpenVideoStudio; not submitted for inference.",
            })
        cursor += duration

    voice_assignments = []
    for character in bundle["characters"]:
        profile = next((p for p in bundle["voice_profiles"]
                        if p.get("voice_profile_id") == character.get("voice_profile_id")), None)
        voice_assignments.append({
            "character_id": character["character_id"],
            "voice_profile_id": character.get("voice_profile_id"),
            "voice_id": profile.get("voice_id") if profile else None,
            "status": "voice_assignment_required", "stable_across_scenes": True,
            "note": "Placeholder only; select and approve a real voice before synthesis.",
        })

    audio_events, elapsed = [], 0.0
    for scene in scenes:
        scene_shots = [x for x in shots if x["scene_id"] == scene["scene_id"]]
        duration = sum(float(x["duration_seconds"]) for x in scene_shots)
        audio_events.append({
            "event_id": "music-" + scene["scene_id"], "kind": "music",
            "scene_id": scene["scene_id"], "status": "asset_selection_required",
            "mood": next((x.get("mood", "") for x in scene_shots if x.get("mood")), ""),
            "start_seconds": round(elapsed, 3), "duration_seconds": round(duration, 3),
            "description": "Select a verified, licensed music asset matching this scene.",
        })
        elapsed += duration
    for shot in shots:
        if shot.get("voiceover_text"):
            audio_events.append({
                "event_id": shot["shot_id"] + "-narration", "kind": "narration",
                "scene_id": shot["scene_id"], "shot_id": shot["shot_id"],
                "status": "voice_assignment_required",
                "text": shot["voiceover_text"],
                "voice_profile_id": shot.get("voice_profile_id"),
                "start_seconds": next((x["start_seconds"] for x in timeline if x["shot_id"] == shot["shot_id"]), 0),
                "duration_seconds": shot["duration_seconds"],
                "note": "Narration is text only; select and approve a voice before TTS.",
            })
        for index, cue in enumerate(shot.get("sound", []), 1):
            audio_events.append({
                "event_id": f"{shot['shot_id']}-sfx-{index}", "kind": cue.get("kind", "sound_effect"),
                "scene_id": shot["scene_id"], "shot_id": shot["shot_id"],
                "status": "asset_selection_required",
                "description": cue.get("description", ""),
                "start_seconds": next((x["start_seconds"] for x in timeline if x["shot_id"] == shot["shot_id"]), 0),
                "duration_seconds": shot["duration_seconds"],
                "note": "Sound cue placeholder only; no audio has been generated.",
            })

    from production.openvideostudio_enrichment import enrich_openvideostudio_package
    enrichment = enrich_openvideostudio_package(bundle, shots, timeline, jobs, voice_assignments)
    shots = enrichment["shots"]
    jobs = enrichment["generation_jobs"]
    voice_assignments = enrichment["voice_assignments"]
    dialogue_requests = enrichment["dialogue_requests"]
    audio_plan = enrichment["audio_plan"]
    continuity_report = enrichment["continuity_report"]

    package = {
        "schema_version": "1.0.0",
        "project": {"project_id": project_id, "title": project["title"], "fps": fps,
                    "aspect_ratio": aspect, "canvas": canvas,
                    "visual_style": project.get("production", {}).get("visual_style", "")},
        "source_engine": "OpenVideoStudio", "source_engine_license": "Apache-2.0",
        "script": bundle["script"], "screenplay_text": bundle["script"].get("content_markdown", ""),
        "scenes": scenes, "shots": shots, "characters": bundle["characters"],
        "environments": bundle["locations"], "locations": bundle["locations"],
        "visual_references": [], "voice_profiles": bundle["voice_profiles"],
        "voice_assignments": voice_assignments, "dialogue_requests": dialogue_requests,
        "shot_timeline": timeline, "generation_jobs": jobs,
        "audio_plan": audio_plan,
        "continuity_report": continuity_report,
        "production_status": "imported_review_required",
        "source_acceptance_report": {
            "schema_result": source_report.get("schema_result", "UNKNOWN"),
            "duration_acceptance": source_duration_acceptance,
            "production_readiness": source_production_readiness,
            "target_duration_seconds": source_report.get("target_duration_seconds"),
            "source_planned_duration_seconds": source_report.get("planned_duration_seconds"),
            "duration_deviation_seconds": source_report.get("duration_deviation_seconds"),
            "human_review_required": True,
        },
        "automatic_generation_performed": False, "automatic_voice_synthesis_performed": False,
        "automatic_audio_generation_performed": False, "human_approval_required_before_generation": True,
        "import_report": {"status": "PASS", "scene_count": len(scenes), "shot_count": len(shots),
                          "generation_job_count": len(jobs), "planned_duration_seconds": round(cursor, 3),
                          "source_duration_acceptance": source_duration_acceptance,
                          "production_readiness": source_production_readiness,
                          "narration_shot_count": sum(bool(x.get("voiceover_text")) for x in shots),
                          "images_generated": False, "video_generated": False, "tts_generated": False},
    }
    root = Path(root).resolve()
    output = (root / "build" / "scene-to-shot" / project_id).resolve()
    if not output.is_relative_to(root):
        raise ValueError("import output path escapes the Studio workspace")
    output.mkdir(parents=True, exist_ok=True)
    package_path = output / "production_package.json"
    if package_path.exists() and payload.get("overwrite") is not True:
        raise FileExistsError("A production package already exists; set overwrite=true to replace it.")
    files = {
        "production_package.json": package, "script.json": bundle["script"],
        "scenes.json": scenes, "shots.json": shots, "characters.json": bundle["characters"],
        "environments.json": bundle["locations"], "voice_profiles.json": bundle["voice_profiles"],
        "voice_assignments.json": voice_assignments, "dialogue_requests.json": dialogue_requests,
        "shot_timeline.json": timeline, "generation_jobs.json": jobs,
        "audio_plan.json": package["audio_plan"], "continuity_report.json": package["continuity_report"],
        "source_acceptance_report.json": package["source_acceptance_report"],
    }
    for name, value in files.items():
        (output / name).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"status": package["production_status"], "project_id": project_id,
            "scene_count": len(scenes), "shot_count": len(shots), "generation_job_count": len(jobs),
            "duration_seconds": round(cursor, 3), "output_dir": str(output.relative_to(root)),
            "files": list(files),
            "message": "OpenVideoStudio bundle imported. All image/video jobs remain unsubmitted and require human approval."}
