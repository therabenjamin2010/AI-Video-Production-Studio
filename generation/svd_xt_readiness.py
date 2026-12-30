"""Non-generative readiness inspection for the local SVD XT Diffusers backend.

This module only inspects installed packages, CUDA devices and the local
Hugging Face cache. It never contacts the network, downloads weights, or runs
model inference.
"""
from __future__ import annotations

import importlib.metadata
import os
import re
from pathlib import Path
from typing import Any

MODEL_ID = "stabilityai/stable-video-diffusion-img2vid-xt-1-1"
CACHE_REPO = "models--stabilityai--stable-video-diffusion-img2vid-xt-1-1"


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _weight_present(folder: Path) -> bool:
    if not folder.is_dir():
        return False
    return any(folder.glob("*.safetensors")) or any(folder.glob("*.bin")) or any(folder.glob("*.pt"))


def _inspect_cache() -> dict[str, Any]:
    configured = os.environ.get("HF_HUB_CACHE") or os.environ.get("HUGGINGFACE_HUB_CACHE")
    if configured:
        cache_root = Path(configured).expanduser()
    elif os.environ.get("HF_HOME"):
        cache_root = Path(os.environ["HF_HOME"]).expanduser() / "hub"
    else:
        cache_root = Path.home() / ".cache" / "huggingface" / "hub"
    repo_root = cache_root / CACHE_REPO
    refs_main = repo_root / "refs" / "main"
    revision = None
    revision_error = None
    if refs_main.is_file():
        try:
            revision = refs_main.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as exc:
            revision_error = f"{type(exc).__name__}: unable to read cached main revision"
    # Hugging Face commit revisions are 40-character hexadecimal SHAs. Validate
    # before joining the value into a filesystem path to reject corrupt refs.
    if revision and not re.fullmatch(r"[0-9a-fA-F]{40}", revision):
        revision_error = "Cached main revision is not a valid 40-character commit SHA."
        revision = None
    snapshot = repo_root / "snapshots" / revision if revision else None
    checks: dict[str, bool] = {}
    if snapshot and snapshot.is_dir():
        checks = {
            "model_index": (snapshot / "model_index.json").is_file(),
            "scheduler_config": (snapshot / "scheduler" / "scheduler_config.json").is_file(),
            "feature_extractor_config": (snapshot / "feature_extractor" / "preprocessor_config.json").is_file(),
            "image_encoder_config": (snapshot / "image_encoder" / "config.json").is_file(),
            "image_encoder_weights": _weight_present(snapshot / "image_encoder"),
            "unet_config": (snapshot / "unet" / "config.json").is_file(),
            "unet_weights": _weight_present(snapshot / "unet"),
            "vae_config": (snapshot / "vae" / "config.json").is_file(),
            "vae_weights": _weight_present(snapshot / "vae"),
        }
    complete = bool(checks) and all(checks.values())
    return {
        "cache_root": str(cache_root),
        "model_id": MODEL_ID,
        "revision": revision,
        "revision_error": revision_error,
        "snapshot_path": str(snapshot) if snapshot and snapshot.is_dir() else None,
        "checks": checks,
        "complete": complete,
    }


def assess_svd_xt_readiness() -> dict[str, Any]:
    """Inspect local prerequisites only; safe to call before user approval."""
    packages = {
        "torch": _package_version("torch"),
        "diffusers": _package_version("diffusers"),
        "transformers": _package_version("transformers"),
        "accelerate": _package_version("accelerate"),
        "Pillow": _package_version("Pillow"),
        "huggingface_hub": _package_version("huggingface-hub"),
    }
    dependencies_ready = all(packages[key] for key in ("torch", "diffusers", "transformers", "accelerate", "Pillow", "huggingface_hub"))
    cuda: dict[str, Any] = {"available": False, "devices": [], "error": None}
    if packages["torch"]:
        try:
            import torch
            cuda["available"] = bool(torch.cuda.is_available())
            if cuda["available"]:
                for index in range(torch.cuda.device_count()):
                    props = torch.cuda.get_device_properties(index)
                    free_bytes, total_bytes = torch.cuda.mem_get_info(index)
                    cuda["devices"].append({
                        "index": index,
                        "name": props.name,
                        "total_memory_bytes": int(total_bytes),
                        "free_memory_bytes": int(free_bytes),
                        "allocated_memory_bytes": int(torch.cuda.memory_allocated(index)),
                    })
        except Exception as exc:
            cuda["error"] = f"{type(exc).__name__}: {exc}"
    cache = _inspect_cache()
    blockers = []
    if not dependencies_ready:
        blockers.append("One or more required Python packages are missing.")
    if not cuda["available"]:
        blockers.append("No usable CUDA GPU is available in this runtime.")
    if cuda["error"]:
        blockers.append("CUDA inspection failed.")
    if cache.get("revision_error"):
        blockers.append("The cached SVD XT main revision reference is unreadable or invalid.")
    if not cache["complete"]:
        blockers.append("The complete SVD XT model snapshot is not present at the cached main revision.")
    ready = not blockers
    return {
        "backend": "svd-xt-diffusers",
        "status": "ready" if ready else "blocked",
        "ready": ready,
        "generation_started": False,
        "weights_downloaded": False,
        "network_accessed": False,
        "inference_started": False,
        "packages": packages,
        "dependencies_ready": dependencies_ready,
        "cuda": cuda,
        "model_cache": cache,
        "blockers": blockers,
        "profile": {"width": 1024, "height": 576, "frames": 25, "fps": 7,
                    "duration_seconds": 25 / 7, "quality_mode": "balanced"},
        "limitations": [
            "This is a prerequisite check, not a generation test or a VRAM sufficiency guarantee.",
            "The Studio adapter loads the model only after a separate human approval and execution action.",
            "SVD XT ignores the text prompt; the reference image conditions the clip.",
        ],
    }
