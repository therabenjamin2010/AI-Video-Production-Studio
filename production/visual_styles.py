"""Selectable visual style presets and deterministic prompt application."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

STYLE_PRESETS: dict[str, dict[str, Any]] = {
    "cinematic_photoreal": {
        "label": "Cinematic photorealism",
        "description": "Photorealistic live-action cinematography, natural skin and material detail, physically plausible lighting, cinematic lens language, restrained film color grading.",
        "negative": ["illustration", "cartoon rendering", "plastic skin", "synthetic CGI appearance"],
    },
    "stylized_3d": {
        "label": "Stylized 3D animation",
        "description": "High-quality stylized 3D animated feature aesthetic, dimensional characters and environments, coherent materials, expressive but controlled shapes, cinematic lighting.",
        "negative": ["flat 2D illustration", "photographic live-action look"],
    },
    "photoreal_3d": {
        "label": "Photorealistic 3D",
        "description": "Physically based 3D rendering, realistic materials, global illumination, detailed geometry, naturalistic camera and lighting, cinematic render quality.",
        "negative": ["flat illustration", "low-poly toy appearance", "hand-drawn outlines"],
    },
    "2d_animation": {
        "label": "2D animation",
        "description": "Polished 2D animation, coherent linework, deliberate shape language, controlled cel shading, expressive poses and consistent illustrated backgrounds.",
        "negative": ["photographic live-action", "3D plastic surfaces"],
    },
    "anime": {
        "label": "Anime",
        "description": "High-quality anime visual language, clean expressive line art, carefully designed character features, composed backgrounds, cinematic anime lighting and color.",
        "negative": ["photographic live-action", "western 3D cartoon rendering"],
    },
    "documentary": {
        "label": "Documentary realism",
        "description": "Observational documentary cinematography, credible real-world locations, natural available light, authentic textures, restrained color and believable camera operation.",
        "negative": ["fantasy illustration", "overly polished advertising look"],
    },
    "stop_motion": {
        "label": "Stop motion",
        "description": "Tactile stop-motion animation aesthetic, handcrafted miniature sets and characters, physical material texture, subtle frame-by-frame imperfections, deliberate lighting.",
        "negative": ["photographic live-action", "smooth generic CGI"],
    },
    "motion_graphics": {
        "label": "Motion graphics",
        "description": "Clear designed motion-graphics aesthetic, purposeful geometric forms, crisp graphic composition, readable visual hierarchy, controlled transitions and polished animation.",
        "negative": ["photographic live-action", "unstructured visual clutter"],
    },
    "balanced_hybrid": {
        "label": "Balanced hybrid: realistic + 3D + motion graphics",
        "description": "A coherent hybrid visual production combining realistic cinematic footage, polished 3D elements and clean motion graphics. Use realistic footage for grounded scenes, 3D for objects or visual explanations, and motion graphics for information. Blend styles deliberately; do not mix incompatible rendering styles within one shot unless the shot explicitly calls for it.",
        "negative": ["random style changes", "inconsistent character design", "unmotivated mixed rendering"],
    },
}

def build_visual_style(style_id: str = "balanced_hybrid", *, custom_description: str | None = None,
                       strength: float = 1.0, scene_overrides: dict[str, str] | None = None,
                       hybrid_components: list[str] | None = None) -> dict[str, Any]:
    """Validate and create a project-level style configuration."""
    if not 0.0 <= strength <= 1.0:
        raise ValueError("style strength must be between 0 and 1")
    if style_id == "custom":
        if not isinstance(custom_description, str) or not custom_description.strip():
            raise ValueError("custom style requires a non-empty custom_description")
        preset = {"label": "Custom", "description": custom_description.strip(), "negative": []}
    else:
        if style_id not in STYLE_PRESETS:
            raise ValueError(f"unknown visual style: {style_id}")
        preset = deepcopy(STYLE_PRESETS[style_id])
    overrides = scene_overrides or {}
    if not isinstance(overrides, dict) or any(not isinstance(k, str) or not isinstance(v, str) or v not in STYLE_PRESETS for k, v in overrides.items()):
        raise ValueError("scene_overrides must map scene IDs to known preset IDs")
    components = hybrid_components or []
    if any(not isinstance(item, str) or item not in STYLE_PRESETS or item == "balanced_hybrid" for item in components):
        raise ValueError("hybrid_components must contain known non-hybrid preset IDs")
    description = preset["description"]
    if components:
        component_text = "; ".join(STYLE_PRESETS[item]["description"] for item in components)
        description = f"{description} Hybrid components available for deliberate shot-level use: {component_text}"
    return {
        "schema_version": "1.0.0", "style_id": style_id, "label": preset["label"],
        "description": description, "negative_constraints": preset["negative"],
        "strength": strength, "scene_overrides": overrides,
        "hybrid_components": components,
        "application": "prompt_conditioning",
        "notes": "Style prompts guide compatible models; they do not guarantee exact rendering or model-level style controls.",
    }

def apply_visual_style(shots: list[dict[str, Any]], style: dict[str, Any]) -> list[dict[str, Any]]:
    """Apply global/scene-level style instructions to image and video prompts."""
    if not isinstance(shots, list):
        raise ValueError("shots must be a list")
    result = deepcopy(shots)
    for shot in result:
        scene_id = shot.get("scene_id")
        selected_id = style.get("scene_overrides", {}).get(scene_id, style.get("style_id"))
        if selected_id == "custom":
            description = style["description"]
            negatives = style.get("negative_constraints", [])
            label = style.get("label", "Custom")
        else:
            preset = STYLE_PRESETS.get(selected_id)
            if preset is None:
                raise ValueError(f"unknown scene visual style: {selected_id}")
            description, negatives, label = preset["description"], preset["negative"], preset["label"]
        generation = shot.setdefault("generation", {})
        marker = f"Visual style ({label}; strength {style.get('strength', 1.0):.2f}): {description}"
        for field in ("image_prompt", "video_prompt"):
            base = generation.get(field, "")
            if not isinstance(base, str):
                raise ValueError(f"shot {shot.get('shot_id')} has invalid {field}")
            if marker not in base:
                generation[field] = f"{base} {marker}".strip()
        existing = generation.get("negative_prompt", "")
        additions = ", ".join(negatives)
        if additions:
            generation["negative_prompt"] = ", ".join(filter(None, [existing, additions]))
        generation["visual_style_id"] = selected_id
        generation["visual_style_label"] = label
        generation["visual_style_strength"] = style.get("strength", 1.0)
    return result


def apply_style_to_reference_plan(reference_plan: dict[str, Any], style: dict[str, Any]) -> dict[str, Any]:
    """Carry the approved project look into character/environment/prop reference prompts."""
    result = deepcopy(reference_plan)
    marker = f"Project visual style ({style.get('label', style.get('style_id'))}): {style.get('description', '')}"
    for asset in result.get("assets", []):
        prompt = asset.get("prompt", "")
        if marker not in prompt:
            asset["prompt"] = f"{prompt} {marker}".strip()
        negatives = style.get("negative_constraints", [])
        if negatives:
            asset["negative_prompt"] = ", ".join(filter(None, [
                asset.get("negative_prompt", ""), ", ".join(negatives)
            ]))
        asset["visual_style_id"] = style.get("style_id")
    result["visual_style_id"] = style.get("style_id")
    return result
