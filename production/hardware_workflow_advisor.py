"""Conservative hardware-aware recommendations for local ComfyUI video workflows.

This is a planning heuristic, not a VRAM estimator or a model runtime check.
It never changes the workflow or starts generation.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

MAX_TEMPLATE_BYTES = 2 * 1024 * 1024


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} must be readable valid JSON") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{label} must contain a JSON object")
    return value


def _recommend_tier(vram: float | None, ram: float | None, gpu_detected: bool) -> tuple[int, int, int, float, str, list[str]]:
    notes: list[str] = []
    if not gpu_detected or vram is None:
        width, height, fps, duration = 512, 320, 8, 1.0
        tier = "unknown_gpu_conservative"
        notes.append("No usable NVIDIA VRAM measurement was available; this is a deliberately conservative starting point, not a CPU/GPU capability claim.")
    elif vram < 6:
        width, height, fps, duration = 384, 256, 8, 1.0
        tier = "under_6gb_vram"
        notes.append("Very limited reported VRAM: expect possible offloading, slow generation or out-of-memory failures.")
    elif vram < 8:
        width, height, fps, duration = 512, 288, 8, 1.0
        tier = "6_to_8gb_vram"
    elif vram < 12:
        width, height, fps, duration = 576, 320, 8, 1.5
        tier = "8_to_12gb_vram"
    elif vram < 16:
        width, height, fps, duration = 640, 360, 12, 2.0
        tier = "12_to_16gb_vram"
    elif vram < 24:
        width, height, fps, duration = 768, 432, 16, 2.0
        tier = "16_to_24gb_vram"
    else:
        width, height, fps, duration = 832, 480, 16, 2.0
        tier = "24gb_plus_vram"

    if ram is not None and ram < 16:
        width = min(width, 512)
        height = min(height, 320)
        fps = min(fps, 8)
        duration = min(duration, 1.0)
        notes.append("System RAM below 16 GB: reduced the starting profile; close other applications and monitor memory.")
        tier += "_ram_limited"
    elif ram is not None and ram < 24:
        duration = min(duration, 2.0)
        notes.append("System RAM below 24 GB: keep initial clips short and monitor memory pressure.")
    elif ram is None:
        notes.append("System RAM could not be measured; memory headroom remains unknown.")
    return width, height, fps, duration, tier, notes


def recommend_workflow_settings(root: str | Path, workflow_template_path: str) -> dict[str, Any]:
    project = Path(root).resolve()
    supplied = Path(workflow_template_path)
    if supplied.is_absolute():
        raise ValueError("workflow template path must be project-relative")
    template_path = (project / supplied).resolve()
    if not template_path.is_relative_to(project) or not template_path.is_file():
        raise ValueError("workflow template must be an existing file inside the project")
    if template_path.stat().st_size > MAX_TEMPLATE_BYTES:
        raise ValueError("workflow template exceeds the 2 MB safety limit")
    template = _read_json(template_path, "workflow template")
    if not isinstance(template.get("workflow"), dict) or not isinstance(template.get("profile"), dict):
        raise ValueError("workflow template must contain workflow and profile objects")
    inventory_path = project / "build/resource-inventory.json"
    if not inventory_path.is_file():
        raise ValueError("No saved hardware inventory. Run a local resource scan first.")
    inventory = _read_json(inventory_path, "resource inventory")
    hardware = inventory.get("hardware", {})
    if not isinstance(hardware, dict):
        hardware = {}
    gpu = hardware.get("gpu", {})
    if not isinstance(gpu, dict):
        gpu = {}
    devices = gpu.get("devices", [])
    valid_vram = [float(d["vram_gb"]) for d in devices
                  if isinstance(d, dict) and isinstance(d.get("vram_gb"), (int, float)) and d["vram_gb"] > 0]
    vram = max(valid_vram) if valid_vram else None
    ram_value = hardware.get("system_memory_gb")
    ram = float(ram_value) if isinstance(ram_value, (int, float)) and ram_value > 0 else None
    gpu_detected = bool(gpu.get("detected")) and vram is not None

    width, height, fps, duration, tier, notes = _recommend_tier(vram, ram, gpu_detected)
    profile = template["profile"]
    current_width = profile.get("width")
    current_height = profile.get("height")
    current_fps = profile.get("fps")
    current_duration = profile.get("duration_seconds")
    try:
        current = {"width": int(current_width), "height": int(current_height),
                   "fps": int(current_fps), "duration_seconds": float(current_duration)}
    except (TypeError, ValueError):
        current = None
    if current and current["width"] > 0 and current["height"] > 0:
        # Preserve the template's aspect ratio while scaling down to the suggested pixel budget.
        ratio = current["width"] / current["height"]
        target_pixels = width * height
        current_pixels = current["width"] * current["height"]
        if current_pixels > target_pixels:
            scale = (target_pixels / current_pixels) ** 0.5
            width = max(64, int(current["width"] * scale) // 8 * 8)
            height = max(64, int(current["height"] * scale) // 8 * 8)
            notes.append("Suggested dimensions were scaled to preserve this workflow template's aspect ratio.")
        else:
            width, height = current["width"], current["height"]
            notes.append("The existing template dimensions are already at or below the heuristic pixel budget; they are retained.")
        # Guard unusual rounding changes.
        if abs((width / height) - ratio) > 0.03:
            height = max(64, int(width / ratio) // 8 * 8)
    current_frames = max(1, round(duration * fps) + 1)
    workload = round((width * height / 1_000_000) * fps * duration, 2)
    limitations = [
        "These are conservative starting settings, not measured model memory requirements.",
        "VRAM thresholds are generic heuristics; model architecture, precision, quantization, attention, offloading, batch size and custom nodes can dominate resource use.",
        "A workflow may impose minimum dimensions, frame counts or divisibility constraints that this advisor cannot infer.",
        "No model weights are loaded, no GPU benchmark is run, and no workflow is modified.",
        "Always run a short local inference smoke test and monitor actual VRAM/RAM before increasing quality or duration.",
    ]
    status = "measured_gpu_heuristic" if gpu_detected else "conservative_unknown_gpu"
    if ram is not None and ram < 8:
        status = "high_memory_risk"
        notes.append("Detected system RAM below 8 GB is a high-risk environment for most local video-generation workflows.")
    return {
        "status": status,
        "workflow_template_path": workflow_template_path,
        "model_family": template.get("model_family", "unknown"),
        "model_name": template.get("model_name"),
        "hardware": {
            "system_memory_gb": ram,
            "gpu_detected": gpu_detected,
            "gpu_devices": devices if isinstance(devices, list) else [],
            "recommended_vram_gb": vram,
            "gpu_detection_method": gpu.get("detection", "unknown"),
        },
        "current_profile": current,
        "recommended_profile": {
            "width": width, "height": height, "fps": fps,
            "duration_seconds": duration, "frames": current_frames,
            "aspect_ratio": round(width / height, 4),
            "workload_index_megapixel_frames": workload,
            "hardware_tier": tier,
        },
        "notes": notes,
        "limitations": limitations,
        "runtime_verified": False,
        "workflow_modified": False,
    }
