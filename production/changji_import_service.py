"""Orchestrate a read-only ChangJi export into the Studio review package."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from production.aspect_ratio import resolve_aspect_ratio
from production.changji_bridge import ChangJiClient
from production.changji_import import map_changji_storyboard


def import_changji_project(root: str | Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Fetch ChangJi story/scripts/shots and save a review-only Studio package."""
    if not isinstance(payload, dict):
        raise ValueError("request body must be an object")
    project_id = str(payload.get("project_id", "")).strip()
    title = str(payload.get("title", "")).strip()
    external_path = str(payload.get("changji_project_path", "")).strip()
    if not project_id or not title or not external_path:
        raise ValueError("project_id, title and changji_project_path are required")
    aspect = str(payload.get("aspect_ratio", "16:9"))
    fps = payload.get("fps", 24)
    if not isinstance(fps, int) or isinstance(fps, bool) or not 1 <= fps <= 120:
        raise ValueError("fps must be an integer from 1 to 120")
    canvas = {"aspect_ratio": aspect, "fps": fps}
    if aspect == "custom":
        canvas["aspect_width"] = payload.get("aspect_width")
        canvas["aspect_height"] = payload.get("aspect_height")
    resolved = resolve_aspect_ratio(canvas)

    client = ChangJiClient()
    health = client.health()
    if health.get("ready") is False or health.get("ok") is False:
        raise RuntimeError("ChangJi service is reachable but reports that it is not ready")
    project_data = client.get_project(external_path)
    story = client.get_story(external_path)
    episodes = project_data.get("episodes")
    if not isinstance(episodes, list) or not episodes:
        raise ValueError("ChangJi project contains no episodes to import")

    episode_shots: dict[str, Any] = {}
    scripts: list[str] = []
    for episode in episodes:
        if not isinstance(episode, dict) or not episode.get("episode_id"):
            continue
        episode_id = str(episode["episode_id"])
        episode_shots[episode_id] = client.get_shots(external_path, episode_id)
        script_data = client.get_script(external_path, episode_id)
        script_text = script_data.get("script", script_data.get("text", ""))
        if isinstance(script_text, str) and script_text.strip():
            scripts.append(f"# {episode.get('title', episode_id)}\n\n{script_text.strip()}")

    screenplay_text = "\n\n".join(scripts)
    package = map_changji_storyboard(
        project_id=project_id,
        title=title,
        story=story,
        episode_shots=episode_shots,
        screenplay_text=screenplay_text,
        visual_style=str(payload.get("visual_style", "balanced_hybrid")),
        aspect_ratio=aspect,
        project_data=project_data,
    )
    cursor = 0.0
    timeline = []
    jobs = []
    for shot in package["shots"]:
        duration = float(shot["duration_seconds"])
        generation = shot["generation"]
        generation.update({
            "image_width": resolved["image"]["width"],
            "image_height": resolved["image"]["height"],
            "video_width": resolved["video"]["width"],
            "video_height": resolved["video"]["height"],
            "fps": fps,
            "frame_count": max(1, round(duration * fps)),
            "image_job_id": shot["shot_id"] + "-image",
            "video_job_id": shot["shot_id"] + "-video",
        })
        timeline.append({
            "shot_id": shot["shot_id"], "scene_id": shot["scene_id"],
            "order": shot["order"], "start_seconds": round(cursor, 3),
            "duration_seconds": duration, "end_seconds": round(cursor + duration, 3),
            "image_job_id": generation["image_job_id"],
            "video_job_id": generation["video_job_id"],
        })
        for engine, prompt, width, height in (
            ("image", generation["image_prompt"], resolved["image"]["width"], resolved["image"]["height"]),
            ("video", generation["video_prompt"], resolved["video"]["width"], resolved["video"]["height"]),
        ):
            jobs.append({
                "job_id": generation[engine + "_job_id"], "engine": engine,
                "shot_id": shot["shot_id"], "scene_id": shot["scene_id"],
                "status": "planned_not_submitted", "prompt": prompt,
                "negative_prompt": generation.get("negative_prompt", ""),
                "width": width, "height": height, "fps": fps,
                "duration_seconds": duration, "reference_asset_ids": [],
                "requires_human_review": True,
                "execution_note": "Imported from ChangJi; not submitted for inference.",
            })
        cursor += duration

    package["project"].update({
        "fps": fps, "canvas": resolved,
    })
    package["shot_timeline"] = timeline
    package["generation_jobs"] = jobs
    package["voice_assignments"] = [
        {"character_id": cid, "voice_id": None, "status": "voice_assignment_required",
         "stable_across_scenes": True}
        for cid in sorted({cid for shot in package["shots"] for cid in shot["continuity"]["character_ids"]})
    ]
    package["dialogue_requests"] = []
    package["audio_plan"] = {
        "duration_seconds": round(cursor, 3), "events": [],
        "warnings": ["ChangJi read-only shot export does not include SFX/BGM cues; add and review audio in Studio."],
        "policy": "No audio generation or asset selection was performed during import.",
    }
    package["continuity_report"] = {
        "status": "review_required",
        "source_character_count": len(project_data.get("characters", [])),
        "source_location_count": len(project_data.get("locations", [])),
        "note": "External IDs and continuity references are preserved in import provenance.",
    }
    package["characters"] = [
        {"character_id": str(c.get("char_id")), "name": str(c.get("name", "")),
         "source_engine": "ChangJi"}
        for c in project_data.get("characters", []) if isinstance(c, dict) and c.get("char_id")
    ]
    package["environments"] = [
        {"environment_id": str(loc.get("location_id")), "name": str(loc.get("name", "")),
         "source_engine": "ChangJi"}
        for loc in project_data.get("locations", []) if isinstance(loc, dict) and loc.get("location_id")
    ]
    package["visual_references"] = []
    package["production_status"] = "imported_review_required"
    package["automatic_generation_performed"] = False
    package["automatic_voice_synthesis_performed"] = False
    package["automatic_audio_generation_performed"] = False
    package["human_approval_required_before_generation"] = True

    root = Path(root).resolve()
    output_dir = (root / "build" / "scene-to-shot" / project_id).resolve()
    if not output_dir.is_relative_to(root):
        raise ValueError("import output path escapes the Studio workspace")
    output_dir.mkdir(parents=True, exist_ok=True)
    package_path = output_dir / "production_package.json"
    if package_path.exists() and not payload.get("overwrite", False):
        raise FileExistsError("A production package already exists for this project; set overwrite=true to replace it.")
    files = {
        "production_package.json": package,
        "scenes.json": package["scenes"],
        "shots.json": package["shots"],
        "characters.json": package["characters"],
        "environments.json": package["environments"],
        "visual_references.json": package["visual_references"],
        "voice_assignments.json": package["voice_assignments"],
        "dialogue_requests.json": package["dialogue_requests"],
        "shot_timeline.json": timeline,
        "generation_jobs.json": jobs,
        "audio_plan.json": package["audio_plan"],
        "continuity_report.json": package["continuity_report"],
    }
    for filename, value in files.items():
        target = output_dir / filename
        target.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "status": package["production_status"], "project_id": project_id,
        "scene_count": len(package["scenes"]), "shot_count": len(package["shots"]),
        "generation_job_count": len(jobs), "duration_seconds": round(cursor, 3),
        "output_dir": str(output_dir.relative_to(root)),
        "files": list(files), "message": "ChangJi storyboard imported. All generation jobs remain unsubmitted and require human review.",
    }
