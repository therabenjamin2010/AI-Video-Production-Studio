"""Hardware-aware routing for multi-engine 3D asset generation.

Planning only: this module never downloads weights, starts inference, or
launches Blender. Provider adapters can be added behind the stable plan schema.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any

@dataclass(frozen=True)
class Generator:
    key: str
    family: str
    input_modes: tuple[str, ...]
    output_formats: tuple[str, ...]
    min_vram_gb: float
    quality_tier: str
    gpu_required: bool
    enabled: bool = True

GENERATORS = {
    "hunyuan3d_2_1_shape": Generator("hunyuan3d_2_1_shape", "object_high_detail", ("image",), ("glb",), 10.0, "high", True),
    "stable_fast_3d": Generator("stable_fast_3d", "object_fast", ("image",), ("glb",), 7.0, "high_preview", True),
    "blender_procedural_nature": Generator("blender_procedural_nature", "nature_environment", ("structured_prompt", "parameters"), ("glb",), 0.0, "procedural", False),
    # TRELLIS.2 requires at least 24 GB on one GPU; keep disabled on the known T4 profile.
    "trellis2": Generator("trellis2", "object_high_detail", ("image",), ("glb",), 24.0, "very_high", True, enabled=False),
}

def _positive_vram(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ValueError("available_vram_gb must be a non-negative number")
    return float(value)

def plan_asset_generation(asset: dict[str, Any], *, available_vram_gb: float | None = None, preferred_quality: str = "balanced") -> dict[str, Any]:
    """Return a deterministic, non-executing generation plan for one asset."""
    if not isinstance(asset, dict):
        raise ValueError("asset must be an object")
    asset_id, category = asset.get("asset_id"), asset.get("category")
    if not isinstance(asset_id, str) or not asset_id.strip():
        raise ValueError("asset.asset_id must be a non-empty string")
    allowed = {"object", "vehicle", "machinery", "prop", "character", "tree", "vegetation", "terrain", "rock", "water", "environment"}
    if category not in allowed:
        raise ValueError("unsupported asset category")
    if preferred_quality not in {"speed", "balanced", "maximum"}:
        raise ValueError("preferred_quality must be speed, balanced, or maximum")
    vram = None if available_vram_gb is None else _positive_vram(available_vram_gb)
    nature = category in {"tree", "vegetation", "terrain", "rock", "water", "environment"}
    if nature:
        selected, reason, fallback = "blender_procedural_nature", "nature_assets_use_parameterized_procedural_generation", None
    elif preferred_quality == "speed":
        selected, reason, fallback = "stable_fast_3d", "speed_priority_selects_fast_image_to_3d", "hunyuan3d_2_1_shape"
    elif vram is not None and vram < GENERATORS["hunyuan3d_2_1_shape"].min_vram_gb:
        selected, reason, fallback = "stable_fast_3d", "available_vram_below_hunyuan_shape_minimum", None
    else:
        selected, reason, fallback = "hunyuan3d_2_1_shape", "high_detail_shape_generation_selected", "stable_fast_3d"
    generator = GENERATORS[selected]
    if generator.gpu_required and vram is not None and vram < generator.min_vram_gb:
        return {"asset_id": asset_id, "status": "blocked_hardware", "selected_generator": selected,
                "fallback_generator": fallback, "required_vram_gb": generator.min_vram_gb,
                "available_vram_gb": vram, "reason": reason, "execution_started": False}
    return {"asset_id": asset_id, "status": "planned", "selected_generator": selected,
            "fallback_generator": fallback, "output_format": "glb", "reason": reason,
            "available_vram_gb": vram, "execution_started": False,
            "postprocess": ["validate_mesh_and_materials", "normalize_scale_and_origin",
                            "check_uv_and_texture_integrity", "optimize_geometry",
                            "export_glb", "render_reference_images"],
            "downstream": {"blender": "approved_glb", "threejs": "optimized_approved_glb",
                           "wan": "rendered_reference_images_and_identity_notes"}}

def generator_readiness(*, available_vram_gb: float | None = None) -> list[dict[str, Any]]:
    """Describe compatibility without importing packages or probing hardware."""
    vram = None if available_vram_gb is None else _positive_vram(available_vram_gb)
    result = []
    for item in GENERATORS.values():
        if not item.enabled:
            state = "disabled_pending_hardware_or_adapter"
        elif item.gpu_required and vram is not None and vram < item.min_vram_gb:
            state = "blocked_insufficient_vram"
        else:
            state = "adapter_not_installed"
        result.append({"generator": item.key, "family": item.family, "minimum_vram_gb": item.min_vram_gb,
                       "quality_tier": item.quality_tier, "state": state, "execution_started": False})
    return result
