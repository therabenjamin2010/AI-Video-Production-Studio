"""Deterministic character, environment and shot continuity audit.

This engine checks structured production records. It does not perform face recognition,
image similarity analysis, or infer unstated visual facts.
"""
from __future__ import annotations

from typing import Any


def _issue(report: list[dict[str, Any]], severity: str, code: str, message: str,
           *, entity_id: str | None = None, scene_id: str | None = None,
           shot_id: str | None = None, suggested_action: str) -> None:
    report.append({
        "severity": severity, "code": code, "entity_id": entity_id,
        "scene_id": scene_id, "shot_id": shot_id, "message": message,
        "suggested_action": suggested_action,
    })


def build_continuity_report(
    scenes: list[dict[str, Any]], shots: list[dict[str, Any]],
    characters: list[dict[str, Any]], environments: list[dict[str, Any]],
    consistency_profiles: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Audit IDs, approved bible fields, voice IDs, visual locks and shot state."""
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("scenes must be a non-empty list")
    profiles = consistency_profiles or []
    issues: list[dict[str, Any]] = []
    character_ids = [c.get("character_id") for c in characters]
    environment_ids = [e.get("location_id") for e in environments]
    for entity_id in sorted({value for value in character_ids if value and character_ids.count(value) > 1}):
        _issue(issues, "error", "duplicate_character_bible_id",
               f"More than one character bible record uses ID '{entity_id}'.",
               entity_id=entity_id, suggested_action="Merge duplicate character records and preserve one stable character ID.")
    for entity_id in sorted({value for value in environment_ids if value and environment_ids.count(value) > 1}):
        _issue(issues, "error", "duplicate_environment_bible_id",
               f"More than one environment bible record uses ID '{entity_id}'.",
               entity_id=entity_id, suggested_action="Merge duplicate environment records and preserve one stable location ID.")
    char_by_id = {c.get("character_id"): c for c in characters}
    env_by_id = {e.get("location_id"): e for e in environments}
    profile_by_subject = {p.get("subject_id"): p for p in profiles}
    scene_states: list[dict[str, Any]] = []
    previous_character_voice: dict[str, str] = {}
    seen_scene_ids: set[str] = set()

    for scene in scenes:
        sid = scene.get("scene_id")
        if not sid or sid in seen_scene_ids:
            _issue(issues, "error", "duplicate_or_missing_scene_id", "Scene ID is missing or duplicated.",
                   entity_id=sid, scene_id=sid, suggested_action="Assign every scene a unique, stable scene_id.")
        seen_scene_ids.add(sid)
        location_id = scene.get("location_id") or "unspecified-location"
        if location_id not in env_by_id:
            _issue(issues, "error", "unknown_location", f"Location '{location_id}' has no environment bible entry.",
                   entity_id=location_id, scene_id=sid, suggested_action="Add or correct the location bible entry.")
        else:
            env = env_by_id[location_id]
            identity = env.get("environment_identity", {})
            if env.get("status") != "approved" or not identity.get("locked_attributes"):
                _issue(issues, "warning", "environment_not_locked",
                       f"Environment '{location_id}' has no approved locked baseline.",
                       entity_id=location_id, scene_id=sid,
                       suggested_action="Review architecture, layout, lighting and locked set attributes, then approve the environment bible.")

        character_ids = list(scene.get("character_ids", []))
        for cid in character_ids:
            character = char_by_id.get(cid)
            if character is None:
                _issue(issues, "error", "unknown_character", f"Character '{cid}' has no character bible entry.",
                       entity_id=cid, scene_id=sid, suggested_action="Add or correct the character bible entry.")
                continue
            visual = character.get("visual_identity", {})
            missing = [key for key in ("face", "hair", "wardrobe_baseline") if not str(visual.get(key, "")).strip()]
            if missing or character.get("status") != "approved":
                _issue(issues, "warning", "character_baseline_incomplete",
                       f"Character '{cid}' has unapproved or incomplete visual baseline: {', '.join(missing) or 'approval pending'}.",
                       entity_id=cid, scene_id=sid,
                       suggested_action="Complete and approve face, hair, body/build and baseline wardrobe details; do not invent missing traits.")
            voice_id = character.get("voice_profile_id")
            if not isinstance(voice_id, str) or not voice_id.strip():
                _issue(issues, "error", "missing_voice_profile_id", f"Character '{cid}' has no stable voice_profile_id.",
                       entity_id=cid, scene_id=sid, suggested_action="Assign one persistent voice_profile_id and reuse it in every scene.")
            elif cid in previous_character_voice and previous_character_voice[cid] != voice_id:
                _issue(issues, "error", "voice_profile_changed", f"Character '{cid}' changed voice profile between scenes.",
                       entity_id=cid, scene_id=sid, suggested_action="Restore the character's approved voice_profile_id unless a scripted recast is explicitly approved.")
            elif voice_id:
                previous_character_voice[cid] = voice_id

            profile = profile_by_subject.get(cid)
            if profile is None:
                _issue(issues, "warning", "missing_character_consistency_profile",
                       f"Character '{cid}' has no generation consistency profile.",
                       entity_id=cid, scene_id=sid,
                       suggested_action="Create a profile with approved identity_lock, wardrobe_lock and reference assets.")
            else:
                if not profile.get("identity_lock"):
                    _issue(issues, "warning", "identity_lock_missing", f"Character '{cid}' profile has no identity lock.",
                           entity_id=cid, scene_id=sid, suggested_action="Add approved identity_lock constraints.")
                if not profile.get("wardrobe_lock"):
                    _issue(issues, "warning", "wardrobe_lock_missing", f"Character '{cid}' profile has no wardrobe lock.",
                           entity_id=cid, scene_id=sid, suggested_action="Add the scene-appropriate approved wardrobe lock.")
        scene_states.append({
            "scene_id": sid, "scene_number": scene.get("scene_number", 0),
            "character_states": [{
                "character_id": cid,
                "voice_profile_id": char_by_id.get(cid, {}).get("voice_profile_id"),
                "wardrobe_baseline": char_by_id.get(cid, {}).get("visual_identity", {}).get("wardrobe_baseline", ""),
                "reference_asset_ids": char_by_id.get(cid, {}).get("visual_identity", {}).get("reference_asset_ids", []),
            } for cid in character_ids],
            "location_id": location_id,
            "environment_reference_asset_ids": env_by_id.get(location_id, {}).get("environment_identity", {}).get("reference_asset_ids", []),
            "time_of_day": scene.get("time_of_day", "unspecified"),
            "scripted_continuity_notes": list(scene.get("continuity_notes", [])),
        })

    scene_ids = {s.get("scene_id") for s in scenes}
    shot_ids: set[str] = set()
    shot_states: list[dict[str, Any]] = []
    for shot in shots:
        shot_id, sid = shot.get("shot_id"), shot.get("scene_id")
        if not shot_id or shot_id in shot_ids:
            _issue(issues, "error", "duplicate_or_missing_shot_id", "Shot ID is missing or duplicated.",
                   entity_id=shot_id, scene_id=sid, shot_id=shot_id,
                   suggested_action="Assign every shot a unique, stable shot_id.")
        shot_ids.add(shot_id)
        if sid not in scene_ids:
            _issue(issues, "error", "shot_scene_unresolved", f"Shot '{shot_id}' references unknown scene '{sid}'.",
                   entity_id=shot_id, scene_id=sid, shot_id=shot_id,
                   suggested_action="Correct the shot's scene_id or restore the missing scene.")
        continuity = shot.get("continuity", {})
        character_ids = continuity.get("character_ids", [])
        location_id = continuity.get("location_id")
        scene = next((item for item in scenes if item.get("scene_id") == sid), {})
        if not location_id:
            location_id = scene.get("location_id") or "unspecified-location"
        for cid in character_ids:
            if cid not in char_by_id:
                _issue(issues, "error", "shot_character_unresolved", f"Shot '{shot_id}' references unknown character '{cid}'.",
                       entity_id=cid, scene_id=sid, shot_id=shot_id,
                       suggested_action="Correct the shot character reference or add the character to the bible.")
        profile_ids = []
        for cid in character_ids:
            profile = profile_by_subject.get(cid)
            if profile:
                profile_ids.append(profile.get("profile_id"))
                if not profile.get("reference_asset_ids") and not profile.get("reference_image_filename"):
                    _issue(issues, "warning", "character_reference_missing",
                           f"Shot '{shot_id}' has no approved image reference attached through character '{cid}'.",
                           entity_id=cid, scene_id=sid, shot_id=shot_id,
                           suggested_action="Generate and approve a character master reference, then attach its asset ID.")
        shot_states.append({
            "shot_id": shot_id, "scene_id": sid, "character_ids": character_ids,
            "location_id": location_id, "consistency_profile_ids": profile_ids,
            "reference_asset_ids": shot.get("generation", {}).get("reference_asset_ids", []),
            "visual_style_id": shot.get("generation", {}).get("visual_style_id"),
            "screen_direction_guidance": shot.get("camera", {}).get("composition", ""),
            "continuity_guidance": shot.get("generation", {}).get("reference_guidance", ""),
        })

    counts = {level: sum(1 for item in issues if item["severity"] == level) for level in ("error", "warning", "info")}
    return {
        "schema_version": "1.0.0",
        "audit_type": "structured_metadata_continuity",
        "visual_recognition_performed": False,
        "summary": {"scene_count": len(scenes), "shot_count": len(shots),
                    "character_count": len(characters), "environment_count": len(environments),
                    "error_count": counts["error"], "warning_count": counts["warning"],
                    "ready_for_review": counts["error"] == 0},
        "scene_states": scene_states, "shot_states": shot_states, "issues": issues,
        "limitations": ["No face recognition or image similarity scoring is performed.",
                        "Only explicitly supplied/scripted continuity notes are recorded; props and appearance changes are not inferred.",
                        "Wardrobe and environment changes require explicit approved production records."],
    }
