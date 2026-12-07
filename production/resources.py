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
        "schema_version": "1.1.0",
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
    inventory["compatibility"] = assess_model_compatibility(inventory, project)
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


def _runtime_capabilities() -> dict[str, Any]:
    """Probe executable/package presence without importing model runtimes."""
    from importlib.util import find_spec

    packages = ("torch", "onnxruntime", "diffusers", "transformers", "cv2")
    available = {}
    for package in packages:
        try:
            available[package] = find_spec(package) is not None
        except (ImportError, ValueError, ModuleNotFoundError):
            available[package] = False
    return {
        "executables": {
            "comfyui_command": shutil.which("comfy"),
            "piper": shutil.which("piper"),
        },
        "python_packages": available,
    }


def assess_model_compatibility(inventory: dict[str, Any], root: str | Path = ".") -> dict[str, Any]:
    """Add conservative readiness assessments; never claim architecture compatibility."""
    project = Path(root).resolve()
    runtime = _runtime_capabilities()
    assessments = []
    for model in inventory.get("models", []):
        path = Path(model.get("path", ""))
        resolved = path if path.is_absolute() else project / path
        kind = model.get("kind", "")
        reasons: list[str] = []
        recommendations: list[str] = []
        status = "manual_verification_required"
        engine = "custom_adapter"

        if kind == "piper_voice" or (model.get("format") == ".onnx" and "voice" in str(path).lower()):
            engine = "piper_tts"
            companion = Path(str(resolved) + ".json")
            if not companion.is_file():
                status = "missing_companion_config"
                reasons.append("Piper ONNX voice config is missing; expected the same filename with .onnx.json appended.")
                recommendations.append("Obtain the matching Piper .onnx.json voice configuration from the same trusted model release.")
            elif not runtime["executables"]["piper"]:
                status = "missing_runtime"
                reasons.append("The matching voice config exists, but the Piper executable was not found on PATH.")
                recommendations.append("Install or expose a compatible local Piper executable, then run a voice smoke test.")
            else:
                status = "candidate_ready_for_smoke_test"
                reasons.append("Piper executable and companion config are present; voice/model compatibility is not yet proven.")
                recommendations.append("Run a short local synthesis test and listen for intelligibility, pronunciation and voice identity.")
        elif kind in {"image_checkpoint", "checkpoint", "checkpoint_or_adapter", "diffusion_model",
                      "lora", "vae", "text_encoder", "controlnet", "upscaler", "embedding"}:
            engine = "comfyui"
            comfy_roots = [project / "ComfyUI", project / "comfyui"]
            if not any(p.is_dir() for p in comfy_roots):
                status = "missing_runtime"
                reasons.append("No ComfyUI installation directory was found in the project root.")
                recommendations.append("Configure the actual ComfyUI installation and verify required custom nodes and workflow.")
            else:
                status = "manual_verification_required"
                reasons.append("ComfyUI folder exists, but model architecture, node support and workflow references were not inspected.")
                recommendations.append("Load the exact model in a matching workflow and run a one-image smoke test.")
        elif kind == "video_model":
            engine = "comfyui_video"
            if not any(p.is_dir() for p in (project / "ComfyUI", project / "comfyui")):
                status = "missing_runtime"
                reasons.append("No ComfyUI installation directory was found in the project root.")
                recommendations.append("Configure the local ComfyUI installation and required video custom nodes.")
            else:
                status = "manual_verification_required"
                reasons.append("ComfyUI is present, but video model architecture, custom nodes and API workflow bindings require verification.")
                recommendations.append("Supply a matching API workflow template and run the one-second local video smoke test.")
        elif model.get("format") == ".onnx":
            engine = "onnxruntime"
            if not runtime["python_packages"]["onnxruntime"]:
                status = "missing_runtime"
                reasons.append("Python package onnxruntime is not discoverable in this studio environment.")
                recommendations.append("Install a compatible ONNX Runtime build only if this model's adapter requires it.")
            else:
                status = "candidate_ready_for_smoke_test"
                reasons.append("ONNX Runtime package is present; model input/output contract and provider support remain unverified.")
                recommendations.append("Run the model-specific adapter's minimal inference test.")
        elif model.get("format") in {".pt", ".pth", ".ckpt", ".safetensors"}:
            engine = "pytorch_or_comfyui"
            if not runtime["python_packages"]["torch"]:
                status = "missing_runtime"
                reasons.append("PyTorch is not discoverable in this studio environment.")
                recommendations.append("Identify the exact model family and required runtime before installing dependencies.")
            else:
                status = "manual_verification_required"
                reasons.append("PyTorch is present, but a weight extension alone cannot identify architecture or required dependencies.")
                recommendations.append("Use the model's documented loader and run a minimal inference test.")
        else:
            status = "manual_verification_required"
            reasons.append("No safe runtime mapping is available for this file type.")
            recommendations.append("Identify the model family, documented loader and supported hardware before use.")

        assessments.append({
            "model_path": model.get("path"),
            "model_name": model.get("name"),
            "engine": engine,
            "status": status,
            "runtime_verified": False,
            "reasons": reasons,
            "recommendations": recommendations,
            "hardware_fit": "unknown",
        })

    statuses = {}
    for item in assessments:
        statuses[item["status"]] = statuses.get(item["status"], 0) + 1
    return {
        "schema_version": "1.0.0",
        "assessed_at": datetime.now(timezone.utc).isoformat(),
        "runtime_capabilities": runtime,
        "summary": {"model_count": len(assessments), "by_status": statuses,
                    "smoke_test_required": len(assessments)},
        "assessments": assessments,
        "limitations": [
            "Presence checks do not prove a runtime can load a particular model.",
            "No weights are loaded and no inference is performed by this advisor.",
            "Hardware fit remains unknown without model-specific architecture and memory requirements.",
            "A candidate-ready status means only that basic runtime prerequisites were found; a smoke test is still required.",
        ],
    }
