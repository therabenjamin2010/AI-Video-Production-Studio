"""Local model and hardware inventory for the production studio.

Discovery is metadata-only: it never downloads, loads, or executes model weights.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CONFIG_FILE = "build/resource-config.json"
REPORT_FILE = "build/resource-inventory.json"
MAX_FILES = 5000
MODEL_TYPES = {
    ".safetensors": "checkpoint_or_adapter",
    ".ckpt": "checkpoint",
    ".pt": "pytorch_model",
    ".pth": "pytorch_model",
    ".gguf": "llm_or_quantized_model",
    ".onnx": "onnx_model",
    ".bin": "model_or_component",
    ".model": "tokenizer_or_model",
    ".tflite": "tflite_model",
    ".pb": "tensorflow_model",
    ".engine": "tensorrt_engine",
    ".voice": "voice_model",
    ".onnx_data": "onnx_data",
}
FOLDER_HINTS = {
    "checkpoints": "image_checkpoint",
    "diffusion_models": "diffusion_model",
    "unet": "diffusion_model",
    "loras": "lora",
    "vae": "vae",
    "text_encoders": "text_encoder",
    "clip": "text_encoder",
    "embeddings": "embedding",
    "controlnet": "controlnet",
    "upscale_models": "upscaler",
    "vae_approx": "vae",
    "voices": "piper_voice",
    "piper": "piper_voice",
    "tts": "tts_model",
    "whisper": "speech_recognition",
    "video_models": "video_model",
    "models": "generic_model",
}


def _safe_project_path(root: Path, value: str) -> Path:
    supplied = Path(value).expanduser()
    resolved = (supplied if supplied.is_absolute() else root / supplied).resolve()
    if not resolved.is_relative_to(root.resolve()):
        # Absolute external paths are intentional scan roots, not output paths.
        if not supplied.is_absolute():
            raise ValueError(f"resource path escapes project root: {value}")
    return resolved


def _hardware() -> dict[str, Any]:
    memory_gb = None
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        memory_gb = round(pages * page_size / (1024 ** 3), 2)
    except (AttributeError, OSError, ValueError):
        pass
    result: dict[str, Any] = {
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "processor": platform.processor() or platform.machine(),
        "logical_cpu_count": os.cpu_count(),
        "system_memory_gb": memory_gb,
        "gpu": {"detected": False, "devices": [], "detection": "nvidia-smi"},
        "python": platform.python_version(),
        "tools": {name: shutil.which(name) for name in ("ffmpeg", "ffprobe", "nvidia-smi", "comfy")},
    }
    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi:
        try:
            proc = subprocess.run(
                [nvidia_smi, "--query-gpu=name,memory.total,driver_version",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5, check=False,
            )
            if proc.returncode == 0:
                devices = []
                for line in proc.stdout.splitlines():
                    parts = [part.strip() for part in line.split(",")]
                    if len(parts) >= 3:
                        try:
                            vram = round(float(parts[1]) / 1024, 2)
                        except ValueError:
                            vram = None
                        devices.append({"name": parts[0], "vram_gb": vram, "driver": parts[2]})
                result["gpu"] = {"detected": bool(devices), "devices": devices,
                                 "detection": "nvidia-smi"}
        except (OSError, subprocess.TimeoutExpired):
            result["gpu"]["detection"] = "nvidia-smi failed"
    return result


def _classify(path: Path) -> tuple[str, list[str]]:
    parts = [part.lower() for part in path.parts]
    folder_type = next((FOLDER_HINTS[p] for p in reversed(parts[:-1]) if p in FOLDER_HINTS), None)
    ext_type = MODEL_TYPES.get(path.suffix.lower(), "unknown")
    kind = folder_type or ext_type
    engines: list[str] = []
    if kind in {"image_checkpoint", "checkpoint", "checkpoint_or_adapter", "diffusion_model",
                "lora", "vae", "text_encoder", "controlnet", "upscaler", "embedding"}:
        engines.append("ComfyUI (verify workflow/model architecture)")
    if kind in {"piper_voice", "tts_model"} or path.suffix.lower() in {".onnx", ".onnx_data"}:
        engines.append("Piper TTS (only compatible Piper voice bundles)")
    if kind in {"video_model", "diffusion_model", "checkpoint", "checkpoint_or_adapter",
                "pytorch_model", "onnx_model", "gguf"}:
        engines.append("Custom local adapter (requires matching runtime/workflow)")
    if not engines:
        engines.append("Unassigned — identify model format and runtime")
    return kind, engines


def scan_resources(root: str | Path = ".", directories: list[str] | None = None) -> dict[str, Any]:
    project = Path(root).resolve()
    directories = directories or ["models", "ComfyUI/models", "ComfyUI/models/checkpoints",
                                 "ComfyUI/models/loras", "ComfyUI/models/vae", "voices"]
    found: list[dict[str, Any]] = []
    missing: list[str] = []
    errors: list[dict[str, str]] = []
    visited: set[Path] = set()
    truncated = False
    for configured in directories:
        if not isinstance(configured, str) or not configured.strip():
            raise ValueError("each resource directory must be a non-empty path")
        folder = _safe_project_path(project, configured)
        if not folder.exists():
            missing.append(configured)
            continue
        if not folder.is_dir():
            errors.append({"path": configured, "error": "not a directory"})
            continue
        for current, dirs, files in os.walk(folder, followlinks=False):
            current_path = Path(current)
            dirs[:] = sorted(d for d in dirs if not (current_path / d).is_symlink())
            for filename in sorted(files):
                file_path = current_path / filename
                if file_path.is_symlink() or not file_path.is_file():
                    continue
                if file_path.suffix.lower() not in MODEL_TYPES:
                    continue
                resolved = file_path.resolve()
                if resolved in visited:
                    continue
                visited.add(resolved)
                try:
                    stat = file_path.stat()
                    kind, engines = _classify(file_path)
                    try:
                        relative = str(resolved.relative_to(project))
                    except ValueError:
                        relative = str(resolved)
                    found.append({
                        "name": file_path.name, "path": relative, "format": file_path.suffix.lower(),
                        "kind": kind, "size_bytes": stat.st_size,
                        "size_gb": round(stat.st_size / (1024 ** 3), 3),
                        "modified_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
                        "compatible_engines": engines,
                        "runtime_verified": False,
                    })
                except OSError as exc:
                    errors.append({"path": str(file_path), "error": str(exc)})
                if len(found) >= MAX_FILES:
                    truncated = True
                    break
            if truncated:
                break
        if truncated:
            break
    found.sort(key=lambda item: (item["kind"], item["name"].lower()))
    inventory = {
        "schema_version": "1.0.0",
        "scanned_at": datetime.now(timezone.utc).isoformat(),
        "hardware": _hardware(),
        "scan_directories": directories,
        "summary": {
            "model_file_count": len(found),
            "total_size_bytes": sum(item["size_bytes"] for item in found),
            "by_kind": {kind: sum(1 for item in found if item["kind"] == kind)
                        for kind in sorted({item["kind"] for item in found})},
            "missing_directories": len(missing), "errors": len(errors),
            "truncated": truncated,
        },
        "missing_directories": missing, "errors": errors, "models": found,
        "limitations": [
            "Discovery reads file metadata only; weights are never loaded or executed.",
            "Model family and engine compatibility are folder/extension hints, not verified architecture.",
            "GPU discovery currently uses nvidia-smi; other GPU vendors may not be detected.",
            "Actual runtime compatibility requires a model-specific adapter and a local inference test.",
        ],
    }
    return inventory


def load_resource_config(root: str | Path = ".") -> dict[str, Any]:
    project = Path(root).resolve()
    path = _safe_project_path(project, CONFIG_FILE)
    if path.is_file():
        config = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(config, dict) or not isinstance(config.get("directories"), list):
            raise ValueError("resource configuration must contain a directories list")
        return {"config": config, "saved": True, "config_path": CONFIG_FILE}
    return {"config": {"directories": ["models", "ComfyUI/models", "voices"]},
            "saved": False, "config_path": CONFIG_FILE}


def save_resource_config(root: str | Path, payload: dict[str, Any]) -> dict[str, Any]:
    directories = payload.get("directories")
    if not isinstance(directories, list) or not directories:
        raise ValueError("configure at least one model directory")
    normalized: list[str] = []
    for value in directories:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("model directory entries must be non-empty text")
        _safe_project_path(Path(root).resolve(), value)
        if value not in normalized:
            normalized.append(value)
    project = Path(root).resolve()
    path = _safe_project_path(project, CONFIG_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    config = {"schema_version": "1.0.0", "directories": normalized}
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return {"config": config, "saved": True, "config_path": CONFIG_FILE,
            "message": "Resource scan folders saved."}


def run_resource_scan(root: str | Path = ".") -> dict[str, Any]:
    loaded = load_resource_config(root)
    report = scan_resources(root, loaded["config"]["directories"])
    project = Path(root).resolve()
    path = _safe_project_path(project, REPORT_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report
