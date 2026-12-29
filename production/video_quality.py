"""User-selectable video generation quality profiles. Profiles do not select or install models."""
from __future__ import annotations
from copy import deepcopy
from typing import Any

QUALITY_PROFILES: dict[str, dict[str, Any]] = {
    "balanced": {"label": "Balanced Quality & Speed", "description": "Lower sampling effort for faster iteration.", "width": 832, "height": 480, "fps": 16, "inference_steps": 6, "hardware_policy": "require_workflow_readiness"},
    "maximum": {"label": "Maximum Quality", "description": "More sampling effort at the model-supported resolution; slower generation.", "width": 832, "height": 480, "fps": 16, "inference_steps": 12, "hardware_policy": "require_workflow_readiness"},
}

def get_video_quality_profile(mode: str) -> dict[str, Any]:
    if not isinstance(mode, str) or mode not in QUALITY_PROFILES:
        raise ValueError("quality_mode must be balanced or maximum")
    return deepcopy(QUALITY_PROFILES[mode])

def apply_video_quality_profile(settings: dict[str, Any], mode: str) -> dict[str, Any]:
    if not isinstance(settings, dict):
        raise TypeError("settings must be an object")
    profile = get_video_quality_profile(mode)
    result = dict(settings)
    for key in ("width", "height", "fps"):
        result.setdefault(key, profile[key])
    result["quality_mode"] = mode
    result["quality_profile"] = profile
    return result
