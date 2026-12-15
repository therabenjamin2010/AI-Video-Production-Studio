"""Map ChangJi story/shot exports into the Studio's reviewable storyboard schema.

This module is deliberately pure: it does not call ChangJi, write project files,
approve jobs, or start image/video/audio inference.
"""
from __future__ import annotations

import re
from typing import Any


SHOT_SIZE = {
    "ECU": "extreme_close_up", "CU": "close_up", "MCU": "medium_close_up",
    "MS": "medium", "MLS": "wide", "LS": "wide", "ELS": "extreme_wide",
}
CAMERA_ANGLE = {
    "low": "low", "eye_level": "eye_level", "high": "high",
    "overhead": "overhead", "dutch": "dutch",
}
CAMERA_MOVE = {
    "static": "static", "pan_left": "pan", "pan_right": "pan",
    "tilt_up": "tilt", "tilt_down": "tilt", "push_in": "dolly_in",
    "pull_out": "dolly_out", "handheld": "handheld", "orbit": "orbit",
}


def _slug(value: Any, fallback: str) -> str:
    text = re.sub(r"[^a-z0-9-]+", "-", str(value or "").lower()).strip("-")
    return (text or fallback)[:60]


def _nonempty(value: Any, fallback: str) -> str:
    text = str(value or "").strip()
    return text or fallback


def _shot_rows(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        rows = value
    elif isinstance(value, dict):
        rows = value.get("shots", value.get("items", []))
    else:
        raise ValueError("ChangJi shot export must be a list or an object containing shots")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("ChangJi shot export contains malformed shot records")
    return rows


def map_changji_storyboard(
    project_id: str,
    title: str,
    story: dict[str, Any],
    episode_shots: dict[str, Any],
    screenplay_text: str = "",
    visual_style: str = "balanced_hybrid",
    aspect_ratio: str = "16:9",
    project_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Convert a ChangJi story plus per-episode shot exports into Studio records."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,63}", str(project_id or "")):
        raise ValueError("project_id must be 3-64 lowercase letters, numbers or hyphens")
    if not isinstance(story, dict):
        raise ValueError("ChangJi story must be an object")
    if not isinstance(episode_shots, dict) or not episode_shots:
        raise ValueError("episode_shots must map episode IDs to exported shot lists")
    if aspect_ratio not in {"16:9", "9:16", "1:1", "4:3", "2.39:1", "custom"}:
        raise ValueError("unsupported Studio aspect ratio")

    chapters = story.get("chapters", [])
    chapter_titles = {
        str(ch.get("chapter_id", "")): str(ch.get("title", "")).strip()
        for ch in chapters if isinstance(ch, dict)
    }
    characters = story.get("characters", [])
    character_names = {
        str(ch.get("name", "")).strip(): _slug(ch.get("name"), "character")
        for ch in characters if isinstance(ch, dict) and ch.get("name")
    }
    locations = story.get("locations", [])
    location_names = {
        str(loc.get("name", "")).strip(): loc for loc in locations
        if isinstance(loc, dict) and loc.get("name")
    }
    project_data = project_data if isinstance(project_data, dict) else {}
    asset_characters = {str(c.get("char_id")): c for c in project_data.get("characters", []) if isinstance(c, dict) and c.get("char_id")}
    asset_locations = {str(loc.get("location_id")): loc for loc in project_data.get("locations", []) if isinstance(loc, dict) and loc.get("location_id")}

    scenes: list[dict[str, Any]] = []
    shots: list[dict[str, Any]] = []
    imported_episode_ids: list[str] = []
    for episode_index, (episode_id, raw_rows) in enumerate(episode_shots.items(), 1):
        if not isinstance(episode_id, str) or not episode_id.strip():
            raise ValueError("episode IDs must be non-empty strings")
        rows = _shot_rows(raw_rows)
        if not rows:
            raise ValueError(f"episode {episode_id} contains no storyboard shots")
        imported_episode_ids.append(episode_id)
        episode_prefix = _slug(episode_id, f"episode-{episode_index}")
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            external_scene = _nonempty(row.get("scene_id"), f"scene-{len(grouped)+1}")
            grouped.setdefault(external_scene, []).append(row)

        for scene_index, (external_scene_id, scene_rows) in enumerate(grouped.items(), 1):
            scene_id = f"cj-scene-{episode_index:02d}-{scene_index:03d}"
            mapped_shot_ids: list[str] = []
            dialogue_blocks: list[dict[str, str]] = []
            character_ids: list[str] = []
            durations = 0.0
            actions: list[str] = []
            for shot_index, row in enumerate(scene_rows, 1):
                external_shot_id = _nonempty(row.get("shot_id"), f"shot-{shot_index}")
                shot_id = f"cj-shot-{episode_index:02d}-{len(shots)+1:04d}"
                mapped_shot_ids.append(shot_id)
                visual = _nonempty(row.get("visual_desc"), row.get("first_frame_prompt", "Storyboard shot"))
                duration = row.get("duration_s", 5.0)
                if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not 0 < float(duration) <= 600:
                    raise ValueError(f"shot {external_shot_id} has invalid duration_s")
                duration = float(duration)
                durations += duration
                if visual:
                    actions.append(visual)
                row_chars = row.get("characters", [])
                if not row_chars and isinstance(row.get("char_ids"), list):
                    row_chars = [{"char_id": cid} for cid in row["char_ids"]]
                if not isinstance(row_chars, list):
                    raise ValueError(f"shot {external_shot_id} characters must be a list")
                shot_character_ids = []
                for character in row_chars:
                    if not isinstance(character, dict) or not character.get("char_id"):
                        continue
                    cid = _slug(character["char_id"], "character")
                    shot_character_ids.append(cid)
                    if cid not in character_ids:
                        character_ids.append(cid)
                dialogue = []
                for line in row.get("dialogue", []) or []:
                    if not isinstance(line, dict) or not str(line.get("text", "")).strip():
                        continue
                    source_cid = line.get("char_id")
                    cid = _slug(source_cid, "narrator") if source_cid else "narrator"
                    text = str(line["text"]).strip()
                    delivery = str(line.get("emotion", "")).strip()
                    dialogue.append({"character_id": cid, "text": text, **({"delivery": delivery} if delivery else {})})
                    dialogue_blocks.append({"character_id": cid, "text": text})
                shot = {
                    "schema_version": "1.0.0",
                    "shot_id": shot_id,
                    "project_id": project_id,
                    "scene_id": scene_id,
                    "order": len(shots) + 1,
                    "purpose": _nonempty(row.get("beat"), "story_beat"),
                    "duration_seconds": duration,
                    "visual_action": visual,
                    "dialogue": dialogue,
                    "camera": {
                        "shot_size": SHOT_SIZE.get(str(row.get("shot_size", "MS")).upper(), "other"),
                        "angle": CAMERA_ANGLE.get(str(row.get("camera_angle", "eye_level")).lower(), "other"),
                        "movement": CAMERA_MOVE.get(str(row.get("camera_move", "static")).lower(), "other"),
                        "lighting": str(row.get("lighting", "") or ""),
                    },
                    "continuity": {
                        "character_ids": shot_character_ids,
                        **({"location_id": _slug(row["location_id"], "location")} if row.get("location_id") else {}),
                        "wardrobe_notes": "; ".join(
                            f"{c.get('char_id')}: {c.get('wardrobe_state')}"
                            for c in row_chars if isinstance(c, dict) and c.get("wardrobe_state") and c.get("wardrobe_state") != "default"
                        ),
                    },
                    "generation": {
                        "image_prompt": _nonempty(row.get("first_frame_prompt"), visual),
                        "video_prompt": _nonempty(row.get("motion_prompt"), visual),
                        "negative_prompt": str(row.get("negative_prompt", "") or ""),
                        "reference_asset_ids": [],
                        "preferred_backend": "comfyui",
                        "seed": None,
                    },
                    "status": "planned",
                    "notes": f"Imported from ChangJi episode {episode_id}, shot {external_shot_id}.",
                }
                shots.append(shot)

            first = scene_rows[0]
            location_id = str(first.get("location_id", "") or "")
            location = asset_locations.get(location_id, location_names.get(location_id, {}))
            location_name = str(location.get("name", location_id) or location_id)
            slugline = _nonempty(first.get("where"), location_name or f"EPISODE {episode_index} / SCENE {scene_index}")
            summary = _nonempty(first.get("visual_desc"), chapter_titles.get(episode_id, title))
            scene = {
                "schema_version": "1.0.0",
                "scene_id": scene_id,
                "project_id": project_id,
                "script_id": "changji-screenplay",
                "scene_number": len(scenes) + 1,
                "slugline": slugline,
                "summary": summary,
                "character_ids": character_ids,
                "action": "\n".join(actions),
                "dialogue_blocks": dialogue_blocks,
                "estimated_duration_seconds": round(durations, 3),
                "continuity_notes": [str(r.get("continuity_notes")) for r in scene_rows if r.get("continuity_notes")],
                "shot_ids": mapped_shot_ids,
                "status": "storyboarded",
                "notes": f"ChangJi source episode={episode_id}; scene={external_scene_id}.",
            }
            if location_id:
                scene["location_id"] = _slug(location_id, "location")
            scenes.append(scene)

    if not shots:
        raise ValueError("ChangJi export produced no usable shots")
    return {
        "schema_version": "1.0.0",
        "project": {
            "project_id": project_id, "title": _nonempty(title, "Imported ChangJi project"),
            "visual_style": visual_style, "aspect_ratio": aspect_ratio,
            "source_engine": "ChangJi", "source_project": story.get("project", {}),
        },
        "story": story,
        "screenplay_text": screenplay_text,
        "scenes": scenes,
        "shots": shots,
        "source": {
            "engine": "ChangJi", "episode_ids": imported_episode_ids,
            "external_shot_count": len(shots),
            "external_character_names": [c.get("name") for c in characters if isinstance(c, dict) and c.get("name")],
            "external_character_assets": list(asset_characters.values()),
            "external_location_assets": list(asset_locations.values()),
            "imported_without_media_generation": True,
        },
        "production_status": "imported_review_required",
        "automatic_generation_performed": False,
        "human_approval_required_before_generation": True,
    }
