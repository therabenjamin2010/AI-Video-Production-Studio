"""Evidence-based routing for human-reviewed correction work.

Routing is advisory only. It never edits a timeline, rewrites prompts, or runs
image/video/audio generation.
"""
from __future__ import annotations
from typing import Any

MANUAL_CODES = {
    "no_frames_supplied", "unassigned_detection_requires_human_mapping",
    "semantic_visual_review", "face_appearance_requires_review",
    "region_appearance_requires_review",
}
IMAGE_CODES = {
    "expected_entity_not_detected", "unexpected_entity_detected",
    "duplicate_entity_detection_in_frame", "face_appearance_mismatch",
    "region_appearance_mismatch",
}
VIDEO_CODES = {"low_visual_change_stretch", "motion_artifact", "wrong_camera_motion"}
EDIT_CODES = {
    "abrupt_visual_change_suspected", "clip_duration_mismatch",
    "shot_order_mismatch", "pacing_issue", "transition_issue",
    "audio_sync_offset", "technical_video_issue",
}
AUDIO_CODES = {
    "missing_dialogue_audio", "dialogue_quality_issue", "voice_mismatch",
    "tts_failure", "missing_sound_effect", "sound_effect_mismatch",
    "music_issue", "ambience_issue", "audio_mix_issue", "audio_clipping",
}
TECHNICAL_IMAGE_CODES = {"technical_image_issue", "image_decode_failure"}


def route_correction(corrections: list[dict[str, Any]],
                     diagnostic_evidence: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Choose a conservative correction lane from known issue codes."""
    codes = {str(item.get("issue")) for item in corrections if isinstance(item, dict)}
    evidence = diagnostic_evidence or []
    if not codes:
        action = "manual_review"
        reason = "No supported issue code was supplied; a reviewer must diagnose the asset."
    elif codes & MANUAL_CODES:
        action = "manual_review"
        reason = "At least one finding is uncertain or missing required analysis input; resolve it before any regeneration."
    elif codes & AUDIO_CODES:
        action = "audio_correction"
        reason = "The findings concern dialogue, voice, sound effects, ambience, music or the audio mix."
    elif codes & EDIT_CODES:
        action = "editing_timeline_correction"
        reason = "The findings can often be addressed by trim, ordering, timing, transition, encoding or synchronization changes without regenerating creative content."
    elif codes & VIDEO_CODES:
        action = "video_regeneration_candidate"
        reason = "The findings concern generated motion or camera movement; inspect approved keyframes first and regenerate only if the motion itself is defective."
    elif codes & IMAGE_CODES:
        action = "image_keyframe_regeneration_candidate"
        reason = "The findings concern static composition or appearance; correct the keyframe while preserving approved references and settings."
    elif codes & TECHNICAL_IMAGE_CODES:
        action = "technical_file_repair"
        reason = "Check file integrity, dimensions and export paths before considering creative image regeneration."
    else:
        action = "manual_review"
        reason = "No safe automated correction lane matches the supplied finding."
    return {
        "action": action,
        "reason": reason,
        "issue_codes": sorted(codes),
        "evidence_sources": sorted({str(x.get("source")) for x in evidence if isinstance(x, dict) and x.get("source")}),
        "required_inputs": {
            "image_keyframe_regeneration_candidate": ["human-confirmed visual defect", "approved reference assets", "original generation request"],
            "video_regeneration_candidate": ["human-confirmed motion defect", "approved keyframes", "original video workflow settings"],
            "editing_timeline_correction": ["reviewed edit/timeline", "source clips", "target duration and sync requirements"],
            "audio_correction": ["dialogue/audio manifest", "approved voice cast", "relevant audio assets"],
            "technical_file_repair": ["original media file", "technical QC report", "export settings"],
            "manual_review": ["original media", "linked diagnostic evidence", "reviewer decision"],
        }[action],
        "human_approval_required": True,
        "execution_status": "advisory_only_not_executed",
        "automatic_generation_performed": False,
        "automatic_edit_performed": False,
    }


def route_correction_plan(plan: dict[str, Any]) -> dict[str, Any]:
    """Attach one advisory route to each correction brief without changing approvals."""
    for item in plan.get("corrections", []):
        if isinstance(item, dict):
            item["correction_route"] = route_correction(
                item.get("corrections", []), item.get("diagnostic_evidence", []))
    plan["correction_routing"] = {
        "enabled": True,
        "automatic_action_performed": False,
        "human_approval_required": True,
        "policy": "conservative_evidence_based_advisory",
    }
    return plan
