"""Zero-spend cloud control plane and persistent-storage architecture.

This module is deliberately provider-neutral at runtime. It describes and inspects
storage only; it never provisions cloud resources, downloads models, starts workers,
or launches paid compute.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

CONFIG_RELATIVE = "build/cloud-control-plane.json"
STORAGE_LAYOUT = {
    "models": {"path": "models", "purpose": "Versioned AI checkpoints and engine weights", "target_gb": 650},
    "engines": {"path": "engines", "purpose": "Engine environments and runtime dependencies", "target_gb": 100},
    "assets": {"path": "assets", "purpose": "Shared GLB, textures, reference images and source assets", "target_gb": 150},
    "projects": {"path": "projects", "purpose": "Project files, manifests, scripts and approvals", "target_gb": 50},
    "outputs": {"path": "outputs", "purpose": "Rendered shots, audio, exports and QC reports", "target_gb": 50},
    "staging": {"path": "staging", "purpose": "Temporary downloads, extraction and render scratch", "target_gb": 100},
}
DEFAULT_CONFIG: dict[str, Any] = {
    "schema_version": 1,
    "operating_mode": "hybrid",
    "provider": {
        "preferred": "runpod",
        "adapter_enabled": False,
        "region": "select_at_deployment",
        "gpu_profile": "l40s_48gb",
        "system_ram_gb": 128,
        "cpu_cores": 24,
        "persistent_storage_gb": 1100,
    },
    "budget_policy": {
        "monthly_compute_budget_usd": 0,
        "paid_compute_authorized": False,
        "gpu_jobs_enabled": False,
        "require_explicit_job_approval": True,
        "stop_worker_after_job": True,
    },
    "storage": {
        "mount_env": "STUDIO_STORAGE_ROOT",
        "fallback_relative_path": "studio_storage",
        "layout": STORAGE_LAYOUT,
        "model_cache_policy": "shared_versioned_lazy_load",
        "temporary_cleanup_policy": "remove_only_verified_temporary_files",
    },
    "job_policy": {
        "states": ["planned", "queued", "waiting_for_budget", "waiting_for_worker",
                   "preflight", "running", "checkpointing", "validating",
                   "completed", "failed", "cancelled"],
        "max_gpu_workers": 1,
        "allow_parallel_same_gpu": False,
        "resume_from_checkpoint": True,
        "persist_job_manifests": True,
    },
}


def _safe_config_path(root: Path) -> Path:
    target = (root / CONFIG_RELATIVE).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError("cloud control config path escapes the Studio root")
    return target


def load_cloud_config(root: Path) -> dict[str, Any]:
    path = _safe_config_path(root)
    if not path.is_file():
        return {"config": json.loads(json.dumps(DEFAULT_CONFIG)), "saved": False,
                "config_path": CONFIG_RELATIVE}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        raise ValueError("saved cloud control configuration has an unsupported schema")
    return {"config": value, "saved": True, "config_path": CONFIG_RELATIVE}


def save_cloud_config(root: Path, submitted: dict[str, Any]) -> dict[str, Any]:
    """Save planning preferences only; paid execution remains permanently locked here."""
    if not isinstance(submitted, dict):
        raise ValueError("cloud configuration must be a JSON object")
    provider_input = submitted.get("provider") or {}
    if not isinstance(provider_input, dict):
        raise ValueError("provider configuration must be a JSON object")
    preferred = str(provider_input.get("preferred", "runpod"))
    if preferred not in {"runpod", "provider_neutral"}:
        raise ValueError("provider must be runpod or provider_neutral")
    gpu_profile = str(provider_input.get("gpu_profile", "l40s_48gb"))
    if gpu_profile not in {"l40s_48gb", "a100_80gb", "rtx_pro_6000_96gb"}:
        raise ValueError("unsupported planned GPU profile")
    storage_gb = int((submitted.get("provider") or {}).get("persistent_storage_gb", 1024))
    if storage_gb < 100 or storage_gb > 10000:
        raise ValueError("planned persistent storage must be between 100 and 10000 GB")
    config = json.loads(json.dumps(DEFAULT_CONFIG))
    config["provider"]["preferred"] = preferred
    config["provider"]["gpu_profile"] = gpu_profile
    config["provider"]["persistent_storage_gb"] = storage_gb
    config["budget_policy"].update({
        "monthly_compute_budget_usd": 0,
        "paid_compute_authorized": False,
        "gpu_jobs_enabled": False,
        "require_explicit_job_approval": True,
        "stop_worker_after_job": True,
    })
    target = _safe_config_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, target)
    return {"config": config, "saved": True, "config_path": CONFIG_RELATIVE,
            "message": "Cloud architecture plan saved. Paid compute, provisioning and GPU jobs remain disabled."}


def _disk_info(path: Path) -> dict[str, Any]:
    info: dict[str, Any] = {
        "path": str(path), "exists": path.exists(), "is_mountpoint": False,
        "readable": False, "writable": False, "total_bytes": None,
        "free_bytes": None, "used_bytes": None, "status": "not_present",
    }
    if not path.exists() or not path.is_dir():
        return info
    info["readable"] = os.access(path, os.R_OK)
    info["writable"] = os.access(path, os.W_OK)
    try:
        info["is_mountpoint"] = path.is_mount()
        stat = os.statvfs(path)
        info["total_bytes"] = stat.f_blocks * stat.f_frsize
        info["free_bytes"] = stat.f_bavail * stat.f_frsize
        info["used_bytes"] = info["total_bytes"] - (stat.f_bfree * stat.f_frsize)
        info["status"] = "available" if info["writable"] else "read_only"
    except OSError as exc:
        info["status"] = "inspection_error"
        info["error"] = str(exc)
    return info


def build_cloud_control_snapshot(root: Path) -> dict[str, Any]:
    loaded = load_cloud_config(root)
    config = loaded["config"]
    configured = os.environ.get("STUDIO_STORAGE_ROOT", "").strip()
    if configured:
        storage_root = Path(configured).expanduser()
        if not storage_root.is_absolute():
            storage_root = (root / storage_root).resolve()
    else:
        storage_root = (root / config["storage"]["fallback_relative_path"]).resolve()
    disk = _disk_info(storage_root)
    layout = []
    for key, spec in STORAGE_LAYOUT.items():
        target = (storage_root / spec["path"]).resolve()
        layout.append({
            "id": key, "path": spec["path"], "purpose": spec["purpose"],
            "target_gb": spec["target_gb"], "exists": target.is_dir(),
            "absolute_path": str(target),
        })
    return {
        "status": "ready_for_planning",
        "operating_mode": config["operating_mode"],
        "config_saved": loaded["saved"],
        "config_path": loaded["config_path"],
        "provider": config["provider"],
        "budget_policy": config["budget_policy"],
        "storage": {
            "root": disk,
            "mount_env": config["storage"]["mount_env"],
            "layout": layout,
            "planned_capacity_gb": sum(x["target_gb"] for x in layout),
            "configured_directories_present": sum(1 for x in layout if x["exists"]),
            "configured_directories_total": len(layout),
            "model_cache_policy": config["storage"]["model_cache_policy"],
        },
        "job_policy": config["job_policy"],
        "safety": {
            "provisioning_performed": False,
            "paid_compute_started": False,
            "model_downloads_started": False,
            "kaggle_sessions_modified": False,
            "main_branch_modified": False,
        },
        "next_steps": [
            "Choose and attach a persistent volume when a funded cloud deployment is approved.",
            "Set STUDIO_STORAGE_ROOT to that mounted volume on the production worker.",
            "Run this read-only storage inspection again before initializing directories.",
            "Keep GPU provisioning and model downloads blocked until separately authorized.",
        ],
        "limitations": [
            "This snapshot inspects only the machine running the Studio; it does not query RunPod or another cloud provider.",
            "A planned 1TB volume is not provisioned by this configuration.",
            "Directory presence does not prove a remote volume is persistent or backed up.",
        ],
    }
