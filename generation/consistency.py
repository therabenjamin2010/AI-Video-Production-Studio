"""Reusable, explicit visual locks for character and environment generation."""
from __future__ import annotations
from dataclasses import replace
from typing import Any
from generation.image import ImageGenerationRequest

def apply_consistency_profile(request: ImageGenerationRequest, profile: dict[str, Any]) -> ImageGenerationRequest:
    """Apply approved profile constraints without inventing missing appearance details."""
    profile_id = profile.get("profile_id")
    if not isinstance(profile_id, str) or not profile_id.strip():
        raise ValueError("profile_id must be a non-empty string")
    subject_id = profile.get("subject_id")
    if subject_id and subject_id != request.subject_id:
        raise ValueError(f"profile {profile_id} belongs to subject {subject_id}, not {request.subject_id}")
    lock_fields = ("identity_lock", "wardrobe_lock", "environment_lock", "style_lock")
    additions = []
    for field in lock_fields:
        value = profile.get(field, [])
        if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
            raise ValueError(f"{field} must be a list of non-empty strings")
        additions.extend(value)
    if not additions:
        raise ValueError(f"profile {profile_id} has no visual locks")
    constraints = profile.get("negative_constraints", [])
    if not isinstance(constraints, list) or any(not isinstance(item, str) or not item.strip() for item in constraints):
        raise ValueError("negative_constraints must be a list of non-empty strings")
    reference_filename = profile.get("reference_image_filename")
    lora_name = profile.get("lora_name")
    refs = tuple(profile.get("reference_asset_ids", []))
    if any(not isinstance(item, str) or not item.strip() for item in refs):
        raise ValueError("reference_asset_ids must contain non-empty strings")
    return replace(
        request,
        prompt=", ".join([request.prompt, *additions]),
        negative_prompt=", ".join(filter(None, [request.negative_prompt, *constraints])),
        reference_asset_ids=tuple(dict.fromkeys((*request.reference_asset_ids, *refs))),
        reference_image_filename=request.reference_image_filename or reference_filename,
        reference_strength=profile.get("reference_strength", request.reference_strength),
        lora_name=request.lora_name or lora_name,
        lora_model_strength=profile.get("lora_model_strength", request.lora_model_strength),
        lora_clip_strength=profile.get("lora_clip_strength", request.lora_clip_strength),
        consistency_profile_id=profile_id,
    )
