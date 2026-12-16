"""OpenVideoStudio production enrichment: identity locks, stable voice casting,
audio cue matching, and reviewable media-job preparation.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any


def enrich_openvideostudio_package(bundle: dict[str, Any], shots: list[dict[str, Any]],
                                   timeline: list[dict[str, Any]],
                                   generation_jobs: list[dict[str, Any]],
                                   voice_assignments: list[dict[str, Any]]) -> dict[str, Any]:
    """Return deterministic continuity/audio/job enrichment; never runs inference."""
    characters = {x.get("character_id"): x for x in bundle.get("characters", [])}
    locations = {x.get("location_id"): x for x in bundle.get("locations", [])}
    profiles = {x.get("voice_profile_id"): x for x in bundle.get("voice_profiles", [])}
    timeline_by_shot = {x["shot_id"]: x for x in timeline}
    enriched_shots = deepcopy(shots)
    continuity_rows = []
    for shot in enriched_shots:
        gen = shot.setdefault("generation", {})
        continuity = shot.get("continuity", {})
        character_ids = continuity.get("character_ids", [])
        location_id = continuity.get("location_id")
        refs = list(gen.get("reference_asset_ids", []))
        identity_lines = []
        for character_id in character_ids:
            character = characters.get(character_id)
            if not character:
                continuity_rows.append({"shot_id": shot["shot_id"], "entity_id": character_id,
                                        "status": "missing_character_reference"})
                continue
            identity = character.get("visual_identity", {})
            prompt = identity.get("reference_prompt", "")
            locked = identity.get("locked_attributes", [])
            identity_lines.append(f"Maintain the same character identity for {character.get('display_name', character_id)}. "
                                  f"{prompt} Locked attributes: {', '.join(locked)}.")
            refs.extend(identity.get("reference_asset_ids", []))
            continuity_rows.append({"shot_id": shot["shot_id"], "entity_id": character_id,
                                    "entity_type": "character", "status": "identity_constraints_attached",
                                    "locked_attributes": locked})
        if location_id:
            location = locations.get(location_id)
            if location:
                identity = location.get("visual_identity", location.get("environment_identity", {}))
                prompt = identity.get("reference_prompt", "") if isinstance(identity, dict) else str(identity)
                locked = identity.get("locked_attributes", []) if isinstance(identity, dict) else []
                identity_lines.append(f"Maintain the same environment: {prompt}. Locked environment attributes: {', '.join(locked)}.")
                refs.extend(identity.get("reference_asset_ids", []) if isinstance(identity, dict) else [])
                continuity_rows.append({"shot_id": shot["shot_id"], "entity_id": location_id,
                                        "entity_type": "environment", "status": "identity_constraints_attached",
                                        "locked_attributes": locked})
            else:
                continuity_rows.append({"shot_id": shot["shot_id"], "entity_id": location_id,
                                        "status": "missing_environment_reference"})
        if identity_lines:
            lock_text = " CONTINUITY LOCK: " + " ".join(identity_lines)
            gen["image_prompt"] = str(gen.get("image_prompt", "")) + lock_text
            gen["video_prompt"] = str(gen.get("video_prompt", "")) + lock_text
        gen["reference_asset_ids"] = sorted(set(refs))
        gen["continuity_lock_applied"] = bool(identity_lines)

    # Keep one voice ID/profile per character across every scene. Never guess
    # which character narrates; explicit shot voice_profile_id is required.
    assignments = []
    by_character = {}
    for row in voice_assignments:
        character_id = row["character_id"]
        profile = profiles.get(row.get("voice_profile_id"))
        stable_id = profile.get("voice_id") if profile else None
        approved = bool(profile and profile.get("status") == "approved" and stable_id)
        item = {**row, "voice_id": stable_id,
                "status": "approved" if approved else "voice_assignment_required",
                "stable_across_scenes": True,
                "approval_required": not approved,
                "note": ("Approved stable voice profile; reuse exact voice ID and settings in every scene."
                         if approved else "No approved stable voice selected; audition and approve before synthesis.")}
        assignments.append(item)
        by_character[character_id] = item

    # Build scene/shot aligned music and effects recommendations. Empty catalog
    # intentionally yields unmatched cues rather than inventing licensed assets.
    from audio.sound_design import build_sound_design_plan
    scene_inputs = []
    for scene in bundle.get("scenes", []):
        scene_inputs.append({
            **scene,
            "summary": scene.get("description", scene.get("summary", "")),
            "estimated_duration_seconds": sum(float(s.get("duration_seconds", 0))
                for s in enriched_shots if s.get("scene_id") == scene.get("scene_id")),
        })
    audio_plan = build_sound_design_plan(scene_inputs, enriched_shots, {"assets": []})
    events = audio_plan.get("events", [])
    dialogue_requests = []
    for shot in enriched_shots:
        if shot.get("voiceover_text"):
            profile_id = shot.get("voice_profile_id")
            profile = profiles.get(profile_id)
            approved = bool(profile and profile.get("status") == "approved" and profile.get("voice_id"))
            narration_status = "ready_for_approved_tts" if approved else "voice_assignment_required"
            events.append({
                "event_id": shot["shot_id"] + "-narration",
                "kind": "narration", "scene_id": shot["scene_id"], "shot_id": shot["shot_id"],
                "text": shot["voiceover_text"], "voice_profile_id": profile_id,
                "voice_id": profile.get("voice_id") if profile else None,
                "status": narration_status,
                "start_seconds": timeline_by_shot[shot["shot_id"]]["start_seconds"],
                "duration_seconds": shot["duration_seconds"],
                "note": "Text is preserved. Synthesis is not run during import.",
            })
            if approved:
                dialogue_requests.append({
                    "dialogue_id": shot["shot_id"] + "-narration",
                    "project_id": bundle["project"]["project_id"],
                    "scene_id": shot["scene_id"], "shot_id": shot["shot_id"],
                    "character_id": profile.get("character_id"),
                    "text": shot["voiceover_text"], "voice_profile_id": profile_id,
                    "voice_id": profile["voice_id"], "provider": profile.get("provider"),
                    "model_name": profile.get("model_name"),
                    "language": profile.get("language", "en-US"),
                    "speaking_rate": profile.get("speaking_rate", 1.0),
                    "output_file": "build/dialogue_audio/" + shot["shot_id"] + "-narration.wav",
                    "status": "queued", "requires_human_approval": True,
                    "note": "Ready for explicit approved local TTS execution; not synthesized during import.",
                })
    audio_plan["events"] = sorted(events, key=lambda x: (x.get("start_seconds", 0), x.get("kind", ""), x.get("event_id", "")))
    audio_plan["policy"] = "Only locally present assets with verified licenses may be auto-selected; no audio was generated."
    audio_plan["tts_generated"] = False
    audio_plan["music_or_sfx_generated"] = False

    # Add explicit reference and continuity metadata to both image/video jobs.
    jobs = deepcopy(generation_jobs)
    shot_lookup = {s["shot_id"]: s for s in enriched_shots}
    for job in jobs:
        shot = shot_lookup[job["shot_id"]]
        job["reference_asset_ids"] = shot["generation"].get("reference_asset_ids", [])
        job["continuity_lock_applied"] = shot["generation"].get("continuity_lock_applied", False)
        job["requires_human_review"] = True
        job["status"] = "planned_not_submitted"
    return {
        "shots": enriched_shots, "generation_jobs": jobs, "dialogue_requests": dialogue_requests,
        "voice_assignments": assignments, "audio_plan": audio_plan,
        "continuity_report": {
            "status": "review_required",
            "identity_constraint_count": sum(x["status"] == "identity_constraints_attached" for x in continuity_rows),
            "missing_reference_count": sum(x["status"].startswith("missing_") for x in continuity_rows),
            "records": continuity_rows,
            "note": "Textual identity locks and available reference IDs are attached; visual identity is not verified until generated frames are compared.",
        },
    }
