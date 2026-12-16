"""Prepare OpenVideoStudio narration for the existing approved Piper worker."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def prepare_openvideostudio_voice_inputs(root: str | Path, project_id: str) -> dict[str, Any]:
    if not isinstance(project_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
        raise ValueError("project_id must use 1-64 safe letters, numbers, underscores or hyphens")
    root = Path(root).resolve()
    folder = (root / "build" / "scene-to-shot" / project_id).resolve()
    if not folder.is_relative_to(root):
        raise ValueError("voice input path escapes workspace")
    package_path = folder / "production_package.json"
    if not package_path.is_file():
        raise FileNotFoundError("OpenVideoStudio production package not found")
    package = json.loads(package_path.read_text(encoding="utf-8"))
    if package.get("project", {}).get("project_id") != project_id:
        raise ValueError("production package project ID does not match")
    profiles = {p.get("voice_profile_id"): p for p in package.get("voice_profiles", [])}
    characters = {c.get("character_id"): c for c in package.get("characters", [])}
    approved_cast: dict[str, dict[str, Any]] = {}
    scenes = [{"scene_id": s["scene_id"], "dialogue_blocks": []} for s in package.get("scenes", [])]
    scene_map = {s["scene_id"]: s for s in scenes}
    blocked = []
    for shot in package.get("shots", []):
        text = str(shot.get("voiceover_text", "")).strip()
        if not text:
            continue
        profile_id = shot.get("voice_profile_id")
        profile = profiles.get(profile_id)
        if not profile:
            blocked.append({"shot_id": shot.get("shot_id"), "reason": "voice profile missing"})
            continue
        character_id = profile.get("character_id")
        character = characters.get(character_id)
        if not character_id or not character:
            blocked.append({"shot_id": shot.get("shot_id"), "reason": "profile has no known character"})
            continue
        if profile.get("status") != "approved" or not profile.get("voice_id") or not profile.get("model_name"):
            blocked.append({"shot_id": shot.get("shot_id"), "reason": "voice profile is not approved or lacks voice_id/model_name"})
            continue
        if shot.get("scene_id") not in scene_map:
            blocked.append({"shot_id": shot.get("shot_id"), "reason": "scene reference missing"})
            continue
        approved_cast[character_id] = {
            "character_id": character_id,
            "voice_profile": {
                "project_id": project_id, "voice_profile_id": profile_id,
                "voice_id": profile["voice_id"], "provider": profile.get("provider", "piper"),
                "model_name": profile["model_name"], "language": profile.get("language", "en-US"),
                "speaking_rate": profile.get("speaking_rate", 1.0), "status": "approved",
            },
        }
        scene_map[shot["scene_id"]]["dialogue_blocks"].append({
            "character_id": character_id, "text": text,
            "parenthetical": "Narration",
        })
    scenes = [s for s in scenes if s["dialogue_blocks"]]
    if not approved_cast:
        status = "voice_approval_required"
    else:
        status = "ready_for_explicit_piper_approval"
    scenes_path = folder / "piper_scenes.json"
    cast_path = folder / "approved_voice_cast.json"
    scenes_path.write_text(json.dumps(scenes, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    cast_path.write_text(json.dumps({"assignments": list(approved_cast.values())}, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    return {
        "status": status, "project_id": project_id,
        "scene_count": len(scenes), "narration_line_count": sum(len(s["dialogue_blocks"]) for s in scenes),
        "approved_character_voice_count": len(approved_cast), "blocked_lines": blocked,
        "scenes_file": str(scenes_path.relative_to(root)),
        "voice_cast_file": str(cast_path.relative_to(root)),
        "synthesis_started": False,
        "message": "Prepared inputs for the existing Piper worker. Real synthesis still requires a named reviewer, explicit confirmation, a local Piper executable, and each approved voice model file.",
    }
