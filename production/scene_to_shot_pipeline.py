"""Integrated screenplay-to-shot production planning; no generation is started here."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from production.aspect_ratio import resolve_aspect_ratio
from storyboard.pipeline import screenplay_to_storyboard
from voice.synthesis import build_dialogue_requests


def _safe_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise ValueError("project_id must use 1-64 safe letters, numbers, underscores or hyphens")
    return value


def _project_path(root: Path, value: str, field: str) -> Path:
    if not isinstance(value, str) or not value.strip() or Path(value).is_absolute():
        raise ValueError(f"{field} must be a non-empty project-relative path")
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"{field} escapes the project root")
    return path


def build_scene_to_shot_plan(root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Create a complete reviewable production package from screenplay text.

    This plans assets and timelines only. It never calls image/video/TTS/audio
    inference and never creates or approves generation jobs.
    """
    root = root.resolve()
    project_id = _safe_id(payload.get("project_id", ""))
    title = str(payload.get("title", "")).strip()
    screenplay_text = payload.get("screenplay_text")
    if not title:
        raise ValueError("title is required")
    if not isinstance(screenplay_text, str) or not screenplay_text.strip():
        raise ValueError("screenplay_text is required")
    style = payload.get("visual_style", "balanced_hybrid")
    aspect = payload.get("aspect_ratio", "16:9")
    fps = payload.get("fps", 24)
    if not isinstance(fps, int) or isinstance(fps, bool) or not 1 <= fps <= 120:
        raise ValueError("fps must be an integer from 1 to 120")
    shots_per_scene = payload.get("shots_per_scene")
    if shots_per_scene is not None and (not isinstance(shots_per_scene, int) or isinstance(shots_per_scene, bool) or not 1 <= shots_per_scene <= 5):
        raise ValueError("shots_per_scene must be an integer from 1 to 5")
    canvas = {"aspect_ratio": aspect, "fps": fps}
    if aspect == "custom":
        canvas["aspect_width"] = payload.get("aspect_width")
        canvas["aspect_height"] = payload.get("aspect_height")
    resolved = resolve_aspect_ratio(canvas)
    result = screenplay_to_storyboard(
        screenplay_text, project_id, str(payload.get("script_id") or "screenplay-v1"),
        title, default_scene_seconds=float(payload.get("default_scene_seconds", 30)),
        shots_per_scene=shots_per_scene, visual_style=style,
        custom_style_description=payload.get("custom_style_description"),
        style_strength=float(payload.get("style_strength", 1.0)),
        aspect_ratio=aspect,
    )
    image_size, video_size = resolved["image"], resolved["video"]
    shots = result["shots"]
    for shot in shots:
        shot["generation"].update({
            "image_width": image_size["width"], "image_height": image_size["height"],
            "video_width": video_size["width"], "video_height": video_size["height"],
            "fps": fps, "frame_count": max(1, round(float(shot["duration_seconds"]) * fps)),
        })
        shot["generation"]["image_job_id"] = f"{shot['shot_id']}-image"
        shot["generation"]["video_job_id"] = f"{shot['shot_id']}-video"

    # Voice assignments are looked up once per character and reused verbatim.
    voice_cast = payload.get("voice_cast")
    cast_by_character: dict[str, dict[str, Any]] = {}
    if voice_cast is not None:
        if not isinstance(voice_cast, dict) or not isinstance(voice_cast.get("assignments"), list):
            raise ValueError("voice_cast must contain an assignments list")
        for assignment in voice_cast["assignments"]:
            character_id = assignment.get("character_id")
            profile = assignment.get("voice_profile", {})
            if not isinstance(character_id, str) or character_id in cast_by_character:
                raise ValueError("voice cast has a missing or duplicate character_id")
            if not isinstance(profile, dict) or not profile.get("voice_id"):
                raise ValueError(f"voice profile for {character_id} needs a stable voice_id")
            cast_by_character[character_id] = profile
    speaking_ids = sorted({b.get("character_id") for s in result["scenes"]
                           for b in s.get("dialogue_blocks", []) if b.get("text", "").strip()})
    voice_assignments = []
    for character_id in speaking_ids:
        profile = cast_by_character.get(character_id)
        voice_assignments.append({
            "character_id": character_id,
            "voice_profile_id": profile.get("voice_profile_id") if profile else None,
            "voice_id": profile.get("voice_id") if profile else None,
            "status": "approved" if profile and profile.get("status") == "approved" else
                      ("audition_required" if profile else "voice_assignment_required"),
            "stable_across_scenes": True,
        })
    dialogue_requests = []
    if voice_cast is not None:
        # Draft profiles may be included for planning; actual synthesis remains gated.
        dialogue_requests = build_dialogue_requests(
            result["scenes"], voice_cast, require_approved=False)

    cursor = 0.0
    shot_timeline = []
    for scene in result["scenes"]:
        scene_shots = sorted((s for s in shots if s["scene_id"] == scene["scene_id"]),
                             key=lambda x: x["order"])
        scene_start = cursor
        for shot in scene_shots:
            duration = float(shot["duration_seconds"])
            shot_timeline.append({
                "shot_id": shot["shot_id"], "scene_id": shot["scene_id"],
                "order": shot["order"], "start_seconds": round(cursor, 3),
                "duration_seconds": duration, "end_seconds": round(cursor + duration, 3),
                "image_job_id": shot["generation"]["image_job_id"],
                "video_job_id": shot["generation"]["video_job_id"],
            })
            cursor += duration
        scene["timeline"] = {"start_seconds": round(scene_start, 3),
                             "duration_seconds": round(cursor - scene_start, 3),
                             "end_seconds": round(cursor, 3)}
    sound_events = []
    sound_warnings = []
    for scene in result["scenes"]:
        sound_events.append({
            "event_id": f"music-{scene['scene_id']}", "kind": "music",
            "scene_id": scene["scene_id"], "status": "asset_selection_required",
            "mood": "director_review_required", "start_seconds": scene["timeline"]["start_seconds"],
            "duration_seconds": scene["timeline"]["duration_seconds"],
            "description": "Select a verified, licensed local score matching this scene."
        })
    for shot in shots:
        for index, cue in enumerate(shot.get("sound", []), 1):
            sound_events.append({
                "event_id": f"{shot['shot_id']}-sfx-{index}", "kind": cue.get("kind", "sound_effect"),
                "scene_id": shot["scene_id"], "shot_id": shot["shot_id"],
                "status": "asset_selection_required", "description": cue.get("description", ""),
                "shot_relative_start_seconds": 0,
                "duration_seconds": shot["duration_seconds"],
            })
    jobs = []
    for shot in shots:
        for engine, job_id, width, height in (
            ("image", shot["generation"]["image_job_id"], image_size["width"], image_size["height"]),
            ("video", shot["generation"]["video_job_id"], video_size["width"], video_size["height"]),
        ):
            jobs.append({
                "job_id": job_id, "engine": engine, "shot_id": shot["shot_id"],
                "scene_id": shot["scene_id"], "status": "planned_not_submitted",
                "prompt": shot["generation"]["image_prompt" if engine == "image" else "video_prompt"],
                "negative_prompt": shot["generation"].get("negative_prompt", ""),
                "width": width, "height": height, "fps": fps,
                "duration_seconds": shot["duration_seconds"],
                "reference_asset_ids": shot["generation"].get("reference_asset_ids", []),
                "requires_human_review": True,
                "execution_note": "Not queued. Prepare through the unified generation launcher after asset and model review."
            })
    package = {
        "schema_version": "1.0.0", "project": {
            "project_id": project_id, "title": title, "fps": fps,
            "aspect_ratio": aspect, "canvas": resolved,
            "visual_style": result["visual_style"],
        },
        **result,
        "shot_timeline": shot_timeline,
        "generation_jobs": jobs,
        "voice_assignments": voice_assignments,
        "dialogue_requests": dialogue_requests,
        "audio_plan": {"duration_seconds": round(cursor, 3), "events": sound_events,
                       "warnings": sound_warnings,
                       "policy": "Only verified licensed local assets may be selected automatically; no audio is generated here."},
        "production_status": "planning_complete_review_required",
        "automatic_generation_performed": False,
        "automatic_voice_synthesis_performed": False,
        "automatic_audio_generation_performed": False,
        "human_approval_required_before_generation": True,
    }
    output_dir = _project_path(root, f"build/scene-to-shot/{project_id}", "output directory")
    output_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "production_package.json": package,
        "scenes.json": result["scenes"], "shots.json": shots,
        "characters.json": result["characters"], "environments.json": result["environments"],
        "visual_references.json": result["visual_references"],
        "voice_assignments.json": voice_assignments,
        "dialogue_requests.json": dialogue_requests,
        "shot_timeline.json": shot_timeline,
        "generation_jobs.json": jobs, "audio_plan.json": package["audio_plan"],
        "continuity_report.json": result["continuity_report"],
    }
    for filename, value in files.items():
        (output_dir / filename).write_text(
            json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"status": package["production_status"], "project_id": project_id,
            "scene_count": len(result["scenes"]), "shot_count": len(shots),
            "generation_job_count": len(jobs), "dialogue_line_count": len(dialogue_requests),
            "speaking_character_count": len(speaking_ids),
            "missing_voice_assignments": [x["character_id"] for x in voice_assignments if not x["voice_id"]],
            "duration_seconds": round(cursor, 3), "output_dir": str(output_dir.relative_to(root)),
            "files": list(files), "package": package,
            "message": "Scene-to-shot package created. No image, video, voice or audio inference was started."}
