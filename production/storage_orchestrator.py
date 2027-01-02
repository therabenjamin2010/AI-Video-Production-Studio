"""Zero-spend multi-provider storage policy and catalogue.

This module plans storage placement only. It performs no provider API calls,
uploads, downloads, account changes, or billing actions. Provider adapters remain
disabled until credentials and an explicit future implementation are reviewed.
"""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CATALOG_RELATIVE = Path("build/storage/catalogue.json")
ZERO_SPEND_LOCK = True

PROVIDERS: dict[str, dict[str, Any]] = {
    "huggingface_public": {
        "kind": "hub", "enabled": False, "api_supported": True,
        "privacy": ["public"], "roles": ["licensed_public_models", "public_datasets"],
        "free_capacity_gb": None, "capacity_guaranteed": False,
        "billing_risk": "public best-effort; private quota separate",
        "manual_only": False,
    },
    "huggingface_private": {
        "kind": "hub", "enabled": False, "api_supported": True,
        "privacy": ["private"], "roles": ["private_project_assets"],
        "free_capacity_gb": 100, "capacity_guaranteed": False,
        "billing_risk": "private storage quota; paid upgrades excluded",
        "manual_only": False,
    },
    "cloudflare_r2": {
        "kind": "s3", "enabled": False, "api_supported": True,
        "privacy": ["private", "public"], "roles": ["manifests", "metadata", "small_active_assets"],
        "free_capacity_gb": 10, "capacity_guaranteed": False,
        "billing_risk": "standard storage beyond 10 GB-month is billable; 2027 new-account rate applies",
        "manual_only": False,
    },
    "backblaze_b2": {
        "kind": "s3", "enabled": False, "api_supported": True,
        "privacy": ["private", "public"], "roles": ["backup", "archive"],
        "free_capacity_gb": 10, "capacity_guaranteed": False,
        "billing_risk": "storage beyond 10 GB is billable",
        "manual_only": False,
    },
    "terabox_manual": {
        "kind": "consumer_archive", "enabled": False, "api_supported": False,
        "privacy": ["private"], "roles": ["manual_archive"],
        "free_capacity_gb": 1024, "capacity_guaranteed": False,
        "billing_risk": "advertised tier may be limited-time; 20-file and 4-GB-per-file limits",
        "manual_only": True,
    },
    "deepstorage_manual": {
        "kind": "consumer_archive", "enabled": False, "api_supported": False,
        "privacy": ["private"], "roles": ["manual_archive"],
        "free_capacity_gb": None, "capacity_guaranteed": False,
        "billing_risk": "free API, retention and quota not verified",
        "manual_only": True,
    },
}

def provider_status() -> dict[str, Any]:
    """Return safe capability metadata; never expose credential values."""
    return {
        "zero_spend_lock": ZERO_SPEND_LOCK,
        "providers": {
            name: {**{k: v for k, v in spec.items() if k != "enabled"},
                   "configured": bool(os.environ.get(_credential_env(name), "").strip())
                   if _credential_env(name) else False,
                   "operational": False,
                   "reason": "Planning-only scaffold; network operations are not implemented."}
            for name, spec in PROVIDERS.items()
        },
        "network_operations_performed": False,
        "uploads_enabled": False,
        "downloads_enabled": False,
        "paid_fallback_enabled": False,
    }

def _credential_env(provider: str) -> str | None:
    return {
        "huggingface_public": "HF_TOKEN",
        "huggingface_private": "HF_TOKEN",
        "cloudflare_r2": "R2_ACCESS_KEY_ID",
        "backblaze_b2": "B2_APPLICATION_KEY_ID",
    }.get(provider)

def plan_storage(*, file_role: str, privacy: str, size_bytes: int,
                 license_allows_public: bool = False,
                 preferred: str | None = None) -> dict[str, Any]:
    """Choose a safe destination without contacting providers or assuming quota."""
    if privacy not in {"private", "public"}:
        raise ValueError("privacy must be 'private' or 'public'")
    if size_bytes < 0:
        raise ValueError("size_bytes cannot be negative")
    role = str(file_role).strip().lower()
    if not role or len(role) > 80:
        raise ValueError("file_role is required and must be at most 80 characters")
    if privacy == "public" and not license_allows_public:
        raise ValueError("public placement requires explicit confirmation that the license permits public distribution")
    if preferred and preferred not in PROVIDERS:
        raise ValueError("unknown preferred storage provider")

    candidates: list[str] = []
    if privacy == "public" and license_allows_public and role in {"model", "dataset"}:
        candidates.append("huggingface_public")
    if privacy == "private" and role in {"project", "private_asset"}:
        candidates.append("huggingface_private")
    if role in {"manifest", "metadata", "small_asset"}:
        candidates.append("cloudflare_r2")
    if role in {"backup", "archive", "output"}:
        candidates.append("backblaze_b2")
    # Consumer archive services are suggestions for manual use only, never automated routing.
    if role in {"manual_archive", "bulk_archive"}:
        candidates.extend(["terabox_manual", "deepstorage_manual"])
    if preferred and preferred in candidates:
        candidates.remove(preferred)
        candidates.insert(0, preferred)

    eligible = []
    for name in candidates:
        spec = PROVIDERS[name]
        if privacy not in spec["privacy"]:
            continue
        if spec["manual_only"] or not spec["api_supported"]:
            continue
        # Never assume that a free quota is currently available or that an account exists.
        eligible.append(name)
    selected = eligible[0] if eligible else None
    return {
        "status": "planned_not_executed" if selected else "no_automated_provider",
        "selected_provider": selected,
        "candidate_providers": candidates,
        "file_role": role,
        "privacy": privacy,
        "size_bytes": size_bytes,
        "size_gb": round(size_bytes / (1024 ** 3), 6),
        "public_license_verified": bool(license_allows_public),
        "manual_archive_options": [x for x in candidates if PROVIDERS[x]["manual_only"]],
        "requires_quota_check": True,
        "requires_explicit_provider_enablement": True,
        "upload_performed": False,
        "paid_fallback": False,
        "reason": ("Provider selected for future integration only; credentials, quota and billing must be verified first."
                   if selected else "No safe automated provider matches this role and privacy policy."),
    }

def _catalogue_path(root: Path) -> Path:
    root = root.resolve()
    target = (root / CATALOG_RELATIVE).resolve()
    if not target.is_relative_to(root):
        raise ValueError("catalogue path escapes Studio root")
    return target

def register_object(root: Path, *, local_path: str, file_role: str, privacy: str,
                    license_id: str = "", license_allows_public: bool = False) -> dict[str, Any]:
    """Register an existing local file by SHA-256; never copy or upload it."""
    source = Path(local_path).expanduser()
    if not source.is_absolute():
        source = root / source
    if source.is_symlink() or not source.is_file():
        raise ValueError("local_path must identify an existing regular file, not a symlink")
    source = source.resolve()
    if not source.is_file():
        raise ValueError("local_path must identify an existing regular file, not a symlink")
    digest = hashlib.sha256()
    size = 0
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    placement = plan_storage(file_role=file_role, privacy=privacy, size_bytes=size,
                             license_allows_public=license_allows_public)
    if privacy == "public" and not license_id.strip():
        raise ValueError("public objects require a recorded license_id")
    path = _catalogue_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"schema_version": 1, "objects": []}
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("objects"), list):
            raise ValueError("storage catalogue is invalid or unsupported")
    record = {
        "object_id": uuid.uuid4().hex,
        "filename": source.name,
        "local_path": str(source),
        "size_bytes": size,
        "sha256": digest.hexdigest(),
        "file_role": file_role,
        "privacy": privacy,
        "license_id": license_id.strip() if privacy == "public" else None,
        "placement": placement,
        "registered_at": datetime.now(timezone.utc).isoformat(),
        "remote_upload_performed": False,
    }
    data["objects"].append(record)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return {"status": "registered_locally_only", "object": record,
            "catalogue": str(path.relative_to(root)),
            "safety": {"network_calls": False, "upload": False, "billing": False}}


def read_catalogue(root: Path) -> dict[str, Any]:
    """Return a privacy-safe summary of locally registered assets; never expose paths."""
    root = root.resolve()
    relative = CATALOG_RELATIVE
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("storage catalogue must not be a symlink")
    path = current
    if not path.exists():
        return {"status": "empty", "count": 0, "total_bytes": 0,
                "privacy_counts": {"private": 0, "public": 0},
                "provider_counts": {}, "objects": [],
                "network_calls": False, "uploads_enabled": False}
    if not path.is_file():
        raise ValueError("storage catalogue is not a regular file")
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("schema_version") != 1
            or not isinstance(data.get("objects"), list)):
        raise ValueError("storage catalogue is invalid or unsupported")
    objects: list[dict[str, Any]] = []
    privacy_counts = {"private": 0, "public": 0}
    provider_counts: dict[str, int] = {}
    total_bytes = 0
    for item in data["objects"]:
        if not isinstance(item, dict):
            raise ValueError("storage catalogue contains an invalid object record")
        required = ("object_id", "filename", "size_bytes", "sha256",
                    "file_role", "privacy", "registered_at", "placement")
        if any(key not in item for key in required):
            raise ValueError("storage catalogue object is missing required fields")
        privacy = item["privacy"]
        size = item["size_bytes"]
        placement = item["placement"]
        if privacy not in privacy_counts or not isinstance(size, int) or size < 0:
            raise ValueError("storage catalogue object has invalid privacy or size")
        if not isinstance(placement, dict):
            raise ValueError("storage catalogue object has invalid placement metadata")
        provider = placement.get("selected_provider")
        if provider:
            provider_counts[provider] = provider_counts.get(provider, 0) + 1
        privacy_counts[privacy] += 1
        total_bytes += size
        objects.append({
            "object_id": str(item["object_id"]),
            "filename": str(item["filename"]),
            "size_bytes": size,
            "sha256": str(item["sha256"]),
            "file_role": str(item["file_role"]),
            "privacy": privacy,
            "license_id": item.get("license_id") if privacy == "public" else None,
            "selected_provider": provider,
            "placement_status": str(placement.get("status", "unknown")),
            "placement_reason": str(placement.get("reason", "")),
            "registered_at": str(item["registered_at"]),
            "remote_upload_performed": item.get("remote_upload_performed") is True,
        })
    objects.sort(key=lambda item: item["registered_at"], reverse=True)
    return {
        "status": "available" if objects else "empty",
        "count": len(objects),
        "total_bytes": total_bytes,
        "privacy_counts": privacy_counts,
        "provider_counts": provider_counts,
        "objects": objects,
        "network_calls": False,
        "uploads_enabled": False,
        "paid_fallback_enabled": False,
    }
