"""Adapter for the OpenVideoStudio script + storyboard engine.

The upstream engine is Apache-2.0 licensed and is loaded from a pinned source
checkout at runtime. This adapter maps its scene-based script/storyboard into
the Studio's versioned project, script, scene, shot, character, location, and
voice-profile contracts. It intentionally stops before image/video rendering.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _slug(value: str, fallback: str = "video-project") -> str:
    value = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    value = value[:60].strip("-")
    return value if len(value) >= 3 else fallback


def _split_items(value: str) -> list[str]:
    return [part.strip() for part in (value or "").split(",") if part.strip()]


def _camera_size(value: str) -> str:
    v = (value or "").lower().replace("-", " ").strip()
    mapping = {
        "extreme wide": "extreme_wide",
        "wide": "wide",
        "full": "full",
        "medium": "medium",
        "medium close up": "medium_close_up",
        "close up": "close_up",
        "extreme close up": "extreme_close_up",
        "insert": "insert",
        "over the shoulder": "over_shoulder",
        "over shoulder": "over_shoulder",
        "pov": "point_of_view",
        "point of view": "point_of_view",
    }
    return mapping.get(v, "other")


def _camera_movement(value: str) -> str:
    v = (value or "").lower()
    if "push" in v or "dolly in" in v:
        return "dolly_in"
    if "pull" in v or "dolly out" in v:
        return "dolly_out"
    if "pan" in v:
        return "pan"
    if "tilt" in v:
        return "tilt"
    if "track" in v or "follow" in v:
        return "tracking"
    if "crane" in v or "jib" in v:
        return "crane"
    if "handheld" in v:
        return "handheld"
    if "orbit" in v:
        return "orbit"
    if "zoom" in v:
        return "zoom"
    if not v or "static" in v or "locked" in v:
        return "static"
    return "other"


def _character_prompt(character: dict[str, Any]) -> str:
    fields = [
        character.get("name_or_role", ""),
        character.get("approx_age", ""),
        character.get("gender_presentation", ""),
        character.get("hair", ""),
        character.get("face_shape", ""),
        character.get("skin_tone", ""),
        character.get("eye_features", ""),
        character.get("distinctive_features", ""),
        character.get("wardrobe", ""),
        character.get("accessories", ""),
        character.get("body_build", ""),
        character.get("visual_style", ""),
    ]
    return ", ".join(str(x).strip() for x in fields if str(x or "").strip())


def _environment_prompt(environment: dict[str, Any]) -> str:
    fields = [
        environment.get("architecture", ""),
        environment.get("materials", ""),
        environment.get("lighting", ""),
        environment.get("weather", ""),
        environment.get("time_of_day", ""),
        environment.get("color_palette", ""),
        environment.get("landmarks", ""),
        environment.get("props", ""),
        environment.get("camera_language", ""),
    ]
    return ", ".join(str(x).strip() for x in fields if str(x or "").strip())


def normalize_bundle(
    raw_script: dict[str, Any],
    raw_storyboard: dict[str, Any],
    *,
    premise: str,
    genre: str,
    style: str,
    aspect_ratio: str,
    language: str,
    target_duration_seconds: float,
    audience: str = "General audience",
    project_id: str | None = None,
) -> dict[str, Any]:
    """Convert upstream engine output into validated Studio records."""
    title = str(raw_script.get("title") or "Untitled video").strip()
    project_id = _slug(project_id or title)
    script_id = "script-v1"
    now = _now()
    script_scenes = raw_script.get("scenes") or []
    board_scenes = raw_storyboard.get("scenes") or []
    if not script_scenes or len(script_scenes) != len(board_scenes):
        raise ValueError("Script and storyboard must contain the same non-empty scene count.")

    script_by_number = {int(s["scene_number"]): s for s in script_scenes}
    board_by_number = {int(s["scene_number"]): s for s in board_scenes}
    expected = set(script_by_number)
    if expected != set(board_by_number):
        raise ValueError("Script and storyboard scene numbers do not match.")

    character = raw_storyboard.get("character_identity")
    environment = raw_storyboard.get("environment_identity") or {}
    has_character = isinstance(character, dict) and bool(character.get("name_or_role"))
    character_id = "character-main" if has_character else None
    voice_profile_id = "voice-profile-main" if has_character else None
    location_id = "location-primary"
    scene_ids = [f"scene-{n:03d}" for n in sorted(expected)]
    shot_ids = [f"shot-{n:03d}" for n in sorted(expected)]

    project = {
        "schema_version": "1.0.0",
        "project_id": project_id,
        "title": title,
        "logline": str(raw_script.get("logline") or ""),
        "format": "social_video",
        "status": "storyboard",
        "created_at": now,
        "updated_at": now,
        "language": language,
        "creative_brief": {
            "genre": [genre or "general"],
            "premise": premise,
            "themes": [str(raw_script.get("theme") or "")] if raw_script.get("theme") else [],
            "tone": style,
            "audience": audience,
            "target_duration_seconds": max(1, int(round(target_duration_seconds))),
        },
        "production": {
            "aspect_ratio": aspect_ratio,
            "frame_rate": 30,
            "resolution": "1080p",
            "visual_style": style,
            "audio_language": language,
        },
        "script_ids": [script_id],
        "character_ids": [character_id] if character_id else [],
        "location_ids": [location_id],
        "scene_ids": scene_ids,
    }

    markdown = [
        f"# {title}",
        "",
        f"**Logline:** {raw_script.get('logline', '')}",
        f"**Theme:** {raw_script.get('theme', '')}",
        f"**Genre:** {genre}",
        f"**Target duration:** {target_duration_seconds:g} seconds",
        "",
    ]
    scenes: list[dict[str, Any]] = []
    shots: list[dict[str, Any]] = []
    for n in sorted(expected):
        src = script_by_number[n]
        board = board_by_number[n]
        description = str(src.get("description") or board.get("description") or "").strip()
        narration = str(board.get("narration_text") or "").strip()
        subtitle = str(board.get("subtitle_text") or narration).strip()
        if not description:
            raise ValueError(f"Scene {n} has no description.")
        duration = float(board.get("duration_seconds") or 4.0)
        sid = f"scene-{n:03d}"
        shot_id = f"shot-{n:03d}"
        continuity = str(board.get("continuity_from_previous") or "").strip()
        visual_change = str(board.get("visual_change") or "").strip()
        wardrobe = str(character.get("wardrobe") or "") if has_character else ""
        lighting = str(environment.get("lighting") or "")
        image_prompt = str(board.get("image_prompt") or "").strip()
        video_prompt = str(board.get("video_motion_prompt") or "").strip()
        negative_prompt = str(board.get("negative_prompt") or "").strip()
        if not image_prompt or not video_prompt:
            raise ValueError(f"Scene {n} is missing an image or motion prompt.")
        image_prompt = f"{image_prompt} Compose for {aspect_ratio} framing."
        video_prompt = f"{video_prompt} Preserve {aspect_ratio} framing."

        scenes.append({
            "schema_version": "1.0.0",
            "scene_id": sid,
            "project_id": project_id,
            "script_id": script_id,
            "scene_number": n,
            "slugline": f"SCENE {n:03d} - PRIMARY ENVIRONMENT",
            "summary": description,
            "location_id": location_id,
            "time_of_day": "unspecified",
            "interior_exterior": "unspecified",
            "character_ids": [character_id] if character_id else [],
            "action": description,
            "dialogue_blocks": [],
            "estimated_duration_seconds": duration,
            "continuity_notes": [continuity] if continuity else [],
            "shot_ids": [shot_id],
            "status": "storyboarded",
        })
        shots.append({
            "schema_version": "1.0.0",
            "shot_id": shot_id,
            "project_id": project_id,
            "scene_id": sid,
            "order": n,
            "purpose": str(board.get("narrative_purpose") or description[:180]),
            "duration_seconds": duration,
            "visual_action": " ".join(x for x in [description, visual_change] if x),
            "dialogue": [],
            "sound": [],
            "camera": {
                "shot_size": _camera_size(str(board.get("shot_size") or "medium")),
                "angle": "other",
                "movement": _camera_movement(str(board.get("camera_movement") or "static")),
                "lens_intent": "",
                "composition": str(board.get("camera_change") or ""),
                "lighting": lighting,
            },
            "continuity": {
                "character_ids": [character_id] if character_id else [],
                "location_id": location_id,
                "prop_ids": [],
                "wardrobe_notes": wardrobe,
                "previous_shot_state": continuity,
                "next_shot_state": visual_change,
            },
            "generation": {
                "image_prompt": image_prompt,
                "video_prompt": video_prompt,
                "negative_prompt": negative_prompt,
                "reference_asset_ids": [],
                "preferred_backend": "provider-neutral",
                "seed": None,
            },
            "voiceover_text": narration,
            "voiceover_language": language,
            "subtitle_text": subtitle,
            "mood": str(board.get("mood") or ""),
            "transition_intent": str(board.get("transition_intent") or "hard cut"),
            "status": "planned",
            "notes": "",
        })
        markdown.extend([
            f"## Scene {n}",
            "",
            description,
            "",
            f"**Narration:** {narration}" if narration else "**Narration:** (none)",
            f"**Visual mood:** {board.get('mood', '')}",
            "",
        ])

    script_record = {
        "schema_version": "1.0.0",
        "script_id": script_id,
        "project_id": project_id,
        "title": title,
        "version_number": 1,
        "status": "draft",
        "created_at": now,
        "updated_at": now,
        "author": "OpenVideoStudio engine adapter",
        "format": "other",
        "scene_ids": scene_ids,
        "content_markdown": "\n".join(markdown).strip() + "\n",
    }

    characters: list[dict[str, Any]] = []
    voice_profiles: list[dict[str, Any]] = []
    if has_character:
        prompt = _character_prompt(character)
        locked = [
            str(character.get(k) or "").strip()
            for k in ("hair", "face_shape", "skin_tone", "eye_features", "distinctive_features", "wardrobe", "accessories")
            if str(character.get(k) or "").strip()
        ]
        characters.append({
            "schema_version": "1.0.0",
            "character_id": character_id,
            "project_id": project_id,
            "display_name": str(character.get("name_or_role") or "Main character"),
            "aliases": [],
            "role": "protagonist",
            "story_description": "Recurring visual identity generated by the OpenVideoStudio script/storyboard engine.",
            "personality_traits": [],
            "visual_identity": {
                "reference_prompt": prompt or "Recurring main character; details pending review.",
                "age_appearance": str(character.get("approx_age") or ""),
                "build": str(character.get("body_build") or ""),
                "face": str(character.get("face_shape") or ""),
                "hair": str(character.get("hair") or ""),
                "wardrobe_baseline": str(character.get("wardrobe") or ""),
                "color_palette": [],
                "locked_attributes": locked,
                "reference_asset_ids": [],
            },
            "voice_profile_id": voice_profile_id,
            "continuity_rules": locked,
            "status": "needs_review",
            "notes": "Visual identity is a draft. The voice profile is a placeholder until a TTS voice is selected.",
        })
        voice_profiles.append({
            "schema_version": "1.0.0",
            "voice_profile_id": voice_profile_id,
            "project_id": project_id,
            "character_id": character_id,
            "voice_mode": "built_in_synthetic_voice",
            "language": language,
            "voice_description": "Voice selection pending; this engine generated narration, not character dialogue.",
            "consistency": {
                "reuse_voice_id": True,
                "reuse_settings": True,
                "cross_scene_match": True,
                "notes": "Placeholder only. Assign and audition a real synthetic voice before rendering.",
            },
            "status": "draft",
            "created_at": now,
            "notes": "No actual voice ID has been assigned.",
        })

    environment_prompt = _environment_prompt(environment)
    locations = [{
        "schema_version": "1.0.0",
        "location_id": location_id,
        "project_id": project_id,
        "display_name": "Primary environment",
        "environment_identity": {
            "reference_prompt": environment_prompt or "Primary environment; details pending review.",
            "interior_exterior": "unspecified",
            "architecture": str(environment.get("architecture") or ""),
            "layout": str(environment.get("landmarks") or ""),
            "materials": _split_items(str(environment.get("materials") or "")),
            "lighting_baseline": str(environment.get("lighting") or ""),
            "color_palette": _split_items(str(environment.get("color_palette") or "")),
            "weather_baseline": str(environment.get("weather") or ""),
            "locked_attributes": [
                str(environment.get(k) or "").strip()
                for k in ("architecture", "materials", "lighting", "color_palette", "landmarks")
                if str(environment.get(k) or "").strip()
            ],
            "reference_asset_ids": [],
        },
        "scene_ids": scene_ids,
        "continuity_rules": [
            "Reuse the approved environment reference across all scenes unless a scene explicitly changes location."
        ],
        "status": "draft",
        "notes": "Environment identity is a draft and requires human approval.",
    }]

    bundle = {
        "project": project,
        "script": script_record,
        "scenes": scenes,
        "shots": shots,
        "characters": characters,
        "locations": locations,
        "voice_profiles": voice_profiles,
        "engine_output": {
            "script": raw_script,
            "storyboard": raw_storyboard,
        },
    }

    from schema_validation import validate_record

    schema_map = {
        "project": [project],
        "script": [script_record],
        "scene": scenes,
        "shot": shots,
        "character": characters,
        "location": locations,
        "voice-profile": voice_profiles,
    }
    validation = {}
    for schema_name, records in schema_map.items():
        errors = []
        for index, record in enumerate(records):
            errors.extend(f"record {index}: {error}" for error in validate_record(record, schema_name))
        validation[schema_name] = {"records": len(records), "errors": errors}
    failures = {name: info for name, info in validation.items() if info["errors"]}
    if failures:
        raise ValueError("Normalized Studio records failed schema validation: " + json.dumps(failures, ensure_ascii=False))

    bundle["validation"] = validation
    duration_within_tolerance = abs(sum(s["duration_seconds"] for s in shots) - float(target_duration_seconds)) <= max(1.0, float(target_duration_seconds) * 0.2)
    bundle["report"] = {
        # PASS means records are structurally valid. Production acceptance is
        # tracked separately so a schema-valid but overlong storyboard cannot
        # be mistaken for a duration-compliant deliverable.
        "result": "PASS" if duration_within_tolerance else "PASS_WITH_WARNINGS",
        "schema_result": "PASS", 
        "production_readiness": "READY_FOR_HUMAN_REVIEW" if duration_within_tolerance else "REVIEW_REQUIRED",
        "duration_acceptance": "PASS" if duration_within_tolerance else "FAIL",
        "engine": "OpenVideoStudio",
        "license": "Apache-2.0",
        "project_id": project_id,
        "scene_count": len(scenes),
        "shot_count": len(shots),
        "has_recurring_character": has_character,
        "has_environment_identity": bool(environment_prompt),
        "narration_scene_count": sum(bool(s.get("voiceover_text")) for s in shots),
        "target_duration_seconds": float(target_duration_seconds),
        "planned_duration_seconds": round(sum(s["duration_seconds"] for s in shots), 2),
        "duration_deviation_seconds": round(sum(s["duration_seconds"] for s in shots) - float(target_duration_seconds), 2),
        "duration_within_20_percent": duration_within_tolerance,
        "narrative_quality_warnings": raw_storyboard.get("narrative_quality_warnings", []),
        "acceptance_scope": "script_storyboard_schema_validation_only",
        "human_review_required": True,
        "images_generated": False,
        "video_generated": False,
        "tts_generated": False,
        "music_generated": False,
        "sound_effects_generated": False,
        "voice_profiles_are_placeholders": has_character,
        "schema_validation": validation,
    }
    return bundle


def run_engine(
    *,
    engine_source: Path,
    premise: str,
    genre: str,
    title: str,
    duration: float,
    style: str,
    aspect_ratio: str,
    language: str,
    model: str,
    ollama_url: str,
    output_dir: Path,
    project_id: str | None = None,
    engine_commit: str = "unknown",
    audience: str = "General audience",
) -> dict[str, Any]:
    engine_source = Path(engine_source).resolve()
    if not (engine_source / "creative" / "script.py").is_file():
        raise FileNotFoundError(f"OpenVideoStudio source not found at {engine_source}")
    sys.path.insert(0, str(engine_source))
    from providers.llm.ollama_provider import OllamaProvider
    from creative.script import generate_script
    from creative.storyboard import generate_storyboard

    llm = OllamaProvider(model=model, server=ollama_url)
    if not llm.is_available():
        raise RuntimeError(f"Ollama is not reachable at {ollama_url}")
    prompt = (
        f"Genre: {genre}\n"
        f"Aspect ratio: {aspect_ratio}\n"
        f"Premise: {premise}"
    )
    raw_script = generate_script(llm, prompt, duration, style, language)
    raw_scenes = raw_script.get("scenes")
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise ValueError("OpenVideoStudio script stage returned no scene list.")
    for number, scene in enumerate(raw_scenes, start=1):
        if not isinstance(scene, dict) or not str(scene.get("description") or "").strip():
            raise ValueError(f"OpenVideoStudio script stage returned an empty scene at position {number}.")
        scene["scene_number"] = number
    raw_script["scene_count"] = len(raw_scenes)
    raw_storyboard = generate_storyboard(llm, raw_script, language)
    bundle = normalize_bundle(
        raw_script,
        raw_storyboard,
        premise=premise,
        genre=genre,
        style=style,
        aspect_ratio=aspect_ratio,
        language=language,
        target_duration_seconds=duration,
        audience=audience,
        project_id=project_id or title,
    )
    bundle["report"]["model"] = model
    bundle["report"]["engine_source"] = "https://github.com/mne03005-png/OpenVideoStudio"
    bundle["report"]["engine_commit"] = engine_commit
    bundle["report"]["ollama_url"] = ollama_url
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "project.json": bundle["project"],
        "script.json": bundle["script"],
        "scenes.json": bundle["scenes"],
        "shots.json": bundle["shots"],
        "characters.json": bundle["characters"],
        "locations.json": bundle["locations"],
        "voice_profiles.json": bundle["voice_profiles"],
        "openvideostudio_raw_script.json": raw_script,
        "openvideostudio_raw_storyboard.json": raw_storyboard,
        "openvideostudio_report.json": bundle["report"],
        "openvideostudio_studio_import.json": bundle,
    }
    for filename, data in files.items():
        (output_dir / filename).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    archive = output_dir / "openvideostudio-studio-import.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for filename in files:
            zf.write(output_dir / filename, filename)
    return bundle


def main() -> None:
    parser = argparse.ArgumentParser(description="Run OpenVideoStudio's local script/storyboard engine and adapt its output.")
    parser.add_argument("--engine-source", type=Path, required=True, help="Path to OpenVideoStudio/studio")
    parser.add_argument("--premise", required=True)
    parser.add_argument("--genre", default="Drama")
    parser.add_argument("--title", default="Untitled video")
    parser.add_argument("--duration", type=float, default=60.0)
    parser.add_argument("--style", default="cinematic documentary")
    parser.add_argument("--aspect-ratio", choices=["16:9", "9:16", "1:1", "4:3", "2.39:1"], default="9:16")
    parser.add_argument("--language", default="en")
    parser.add_argument("--audience", default="General audience")
    parser.add_argument("--model", default="qwen3:8b")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--output-dir", type=Path, default=Path("build/openvideostudio-scriptboard"))
    parser.add_argument("--project-id", default=None)
    parser.add_argument("--engine-commit", default="unknown")
    args = parser.parse_args()
    run_engine(
        engine_source=args.engine_source,
        premise=args.premise,
        genre=args.genre,
        title=args.title,
        duration=args.duration,
        style=args.style,
        aspect_ratio=args.aspect_ratio,
        language=args.language,
        model=args.model,
        ollama_url=args.ollama_url,
        output_dir=args.output_dir,
        project_id=args.project_id,
        engine_commit=args.engine_commit,
        audience=args.audience,
    )
    report = json.loads((args.output_dir / "openvideostudio_report.json").read_text(encoding="utf-8"))
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
