"""Safe cloud provider readiness and explicit persistent-volume initialization.

No network calls, provisioning, paid compute, downloads, or worker control occur here.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from production.cloud_control_plane import STORAGE_LAYOUT, _disk_info, build_cloud_control_snapshot


def inspect_provider_readiness(root: Path) -> dict[str, Any]:
    snapshot = build_cloud_control_snapshot(root)
    preferred = snapshot["provider"]["preferred"]
    token_present = bool(os.environ.get("RUNPOD_API_KEY", "").strip()) if preferred == "runpod" else False
    return {
        "provider": preferred,
        "adapter": "runpod_read_only_scaffold" if preferred == "runpod" else "provider_neutral",
        "adapter_implemented": preferred == "runpod",
        "credentials_configured": token_present,
        "credential_source": "RUNPOD_API_KEY environment variable" if token_present else None,
        "remote_api_contacted": False,
        "capacity_inspected": False,
        "workers_listed": False,
        "provisioning_enabled": False,
        "paid_compute_enabled": False,
        "gpu_jobs_enabled": False,
        "status": "credentials_detected_but_remote_checks_not_enabled" if token_present else "credentials_not_configured",
        "message": (
            "A RunPod credential is present in the environment, but this zero-spend adapter does not contact the provider."
            if token_present else
            "Provider adapter scaffold is ready. No credential is configured and no provider connection was attempted."
        ),
    }


def initialize_persistent_storage(root: Path, confirm: bool = False) -> dict[str, Any]:
    """Create only the predefined directory tree on an explicitly mounted volume."""
    if confirm is not True:
        raise ValueError("explicit confirmation is required before initializing persistent storage")
    configured = os.environ.get("STUDIO_STORAGE_ROOT", "").strip()
    if not configured:
        raise ValueError("STUDIO_STORAGE_ROOT is not configured; refusing to initialize the local fallback")
    raw = Path(configured).expanduser()
    if not raw.is_absolute():
        raise ValueError("STUDIO_STORAGE_ROOT must be an absolute path")
    if raw.is_symlink():
        raise ValueError("storage root must not be a symbolic link")
    storage_root = raw.resolve(strict=True)
    if not storage_root.is_dir() or not storage_root.is_mount():
        raise ValueError("storage root must be an existing mounted volume; local folders are not accepted")
    before = _disk_info(storage_root)
    if not before["writable"]:
        raise ValueError("mounted storage volume is not writable")
    marker = storage_root / ".studio-storage.json"
    if marker.exists():
        try:
            existing = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("existing storage marker is invalid; refusing to overwrite it") from exc
        if existing.get("managed_by") != "ai-video-production-studio":
            raise ValueError("storage marker belongs to another system; refusing to modify it")
    targets = [(key, spec, storage_root / spec["path"]) for key, spec in STORAGE_LAYOUT.items()]
    # Validate the entire layout before creating anything, avoiding partial initialization.
    for key, spec, target in targets:
        if target.is_symlink():
            raise ValueError("refusing to initialize a symbolic-link directory: " + spec["path"])
        if target.exists() and not target.is_dir():
            raise ValueError("storage layout path exists but is not a directory: " + spec["path"])
    created: list[str] = []
    for key, spec, target in targets:
        if not target.exists():
            target.mkdir()
            created.append(spec["path"])
    record = {
        "schema_version": 1,
        "managed_by": "ai-video-production-studio",
        "initialized_at": datetime.now(timezone.utc).isoformat(),
        "planned_capacity_gb": sum(x["target_gb"] for x in STORAGE_LAYOUT.values()),
        "directories": {key: spec["path"] for key, spec in STORAGE_LAYOUT.items()},
        "provisioning_performed": False,
        "paid_compute_started": False,
        "model_downloads_started": False,
    }
    if not marker.exists():
        temporary = marker.with_name(marker.name + ".tmp")
        temporary.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, marker)
    after = _disk_info(storage_root)
    return {
        "status": "initialized",
        "root": str(storage_root),
        "created_directories": created,
        "existing_directories_preserved": len(STORAGE_LAYOUT) - len(created),
        "marker": marker.name,
        "disk": after,
        "message": "Predefined Studio storage directories initialized on the verified mounted volume. Existing files were not changed.",
        "safety": {"provisioning_performed": False, "paid_compute_started": False,
                   "model_downloads_started": False, "worker_started": False},
    }
