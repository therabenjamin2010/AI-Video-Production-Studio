"""Aspect-ratio presets and consistent generation/output dimension planning."""
from __future__ import annotations

from typing import Any

PRESETS = {
    "16:9": (16, 9, "Landscape (16:9)"),
    "9:16": (9, 16, "Vertical (9:16)"),
    "1:1": (1, 1, "Square (1:1)"),
    "4:5": (4, 5, "Portrait (4:5)"),
    "3:2": (3, 2, "Photo (3:2)"),
    "21:9": (21, 9, "Ultrawide (21:9)"),
}


def resolve_aspect_ratio(project: dict[str, Any]) -> dict[str, Any]:
    """Resolve a preset or custom canvas into validated output and model sizes."""
    value = project.get("aspect_ratio", "16:9")
    if isinstance(value, dict):
        width, height = value.get("width"), value.get("height")
        if (not isinstance(width, int) or isinstance(width, bool) or
                not isinstance(height, int) or isinstance(height, bool) or
                width < 64 or height < 64 or width > 8192 or height > 8192):
            raise ValueError("custom aspect ratio width and height must be integers from 64 to 8192")
        label = str(value.get("label") or f"Custom ({width}:{height})")
        key = "custom"
    elif value == "custom":
        width, height = project.get("aspect_width"), project.get("aspect_height")
        if (not isinstance(width, int) or isinstance(width, bool) or
                not isinstance(height, int) or isinstance(height, bool) or
                width < 64 or height < 64 or width > 8192 or height > 8192):
            raise ValueError("custom aspect ratio requires aspect_width and aspect_height from 64 to 8192")
        label, key = f"Custom ({width}:{height})", "custom"
    else:
        if value not in PRESETS:
            raise ValueError(f"aspect_ratio must be one of {', '.join(PRESETS)} or custom")
        rw, rh, label = PRESETS[value]
        # Preserve a practical 1080p long edge for the final master.
        width, height = ((1920, round(1920 * rh / rw)) if rw >= rh
                         else (round(1080 * rw / rh), 1080))
        key = value
    if width < 64 or height < 64:
        raise ValueError("resolved aspect ratio dimensions must be at least 64 pixels")
    return {"id": key, "label": label, "width": width, "height": height,
            "ratio_width": width, "ratio_height": height,
            "image": _scaled_dimensions(width, height, 1024),
            "video": _scaled_dimensions(width, height, 832),
            "fps": int(project.get("fps", 24))}


def _scaled_dimensions(width: int, height: int, long_edge: int) -> dict[str, int]:
    scale = long_edge / max(width, height)
    # SD/latent dimensions are rounded to multiples of eight for broad model compatibility.
    w = max(64, round(width * scale / 8) * 8)
    h = max(64, round(height * scale / 8) * 8)
    return {"width": w, "height": h}
