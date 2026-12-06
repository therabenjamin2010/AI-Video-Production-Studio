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
                width < 64 or height < 64 or width > 8192 or height > 8192 or width % 2 or height % 2):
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
        if rw == rh:
            width, height = 1080, 1080
        elif rw > rh:
            width, height = 1920, round(1920 * rh / rw / 2) * 2
        else:
            width, height = round(1920 * rw / rh / 2) * 2, 1920
        key = value
    if width < 64 or height < 64 or width % 2 or height % 2:
        raise ValueError("output width and height must be even integers of at least 64 pixels")
    fps = project.get("fps", 24)
    if not isinstance(fps, int) or isinstance(fps, bool) or not 1 <= fps <= 120:
        raise ValueError("fps must be an integer from 1 to 120")
    return {"id": key, "label": label, "width": width, "height": height,
            "ratio_width": width, "ratio_height": height,
            "image": _scaled_dimensions(width, height, 1024),
            "video": _scaled_dimensions(width, height, 832),
            "fps": fps}


def _scaled_dimensions(width: int, height: int, long_edge: int) -> dict[str, int]:
    scale = long_edge / max(width, height)
    # SD/latent dimensions are rounded to multiples of eight for broad model compatibility.
    w = max(64, round(width * scale / 8) * 8)
    h = max(64, round(height * scale / 8) * 8)
    return {"width": w, "height": h}
