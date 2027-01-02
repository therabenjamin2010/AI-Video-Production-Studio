"""Read-only integrity and recovery planning for the local storage catalogue.

No provider requests, file mutations, uploads, downloads, deletes, or billing occur.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from production.storage_orchestrator import CATALOG_RELATIVE, read_catalogue


def _verified_local_file(root: Path, stored_path: str) -> Path | None:
    root = root.resolve()
    candidate = Path(stored_path)
    if not candidate.is_absolute():
        candidate = root / candidate
    # Resolve and contain the path before opening it; reject symlinked final files.
    if candidate.is_symlink():
        return None
    try:
        resolved = candidate.resolve(strict=True)
        if not resolved.is_relative_to(root) or not resolved.is_file():
            return None
    except (OSError, RuntimeError):
        return None
    return resolved


def _sha256(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def inspect_integrity(root: Path) -> dict[str, Any]:
    """Compare catalogue hashes with contained local files without modifying them."""
    catalogue = read_catalogue(root)
    raw_path = root.resolve() / CATALOG_RELATIVE
    # read_catalogue has already rejected symlinked catalogue paths and bad schema.
    import json
    data = json.loads(raw_path.read_text(encoding="utf-8")) if raw_path.exists() else {"objects": []}
    raw_by_id = {str(item["object_id"]): item for item in data.get("objects", [])}
    results = []
    counts = {"verified": 0, "missing": 0, "modified": 0, "unsafe_path": 0}
    for item in catalogue["objects"]:
        raw = raw_by_id[item["object_id"]]
        path = _verified_local_file(root, str(raw.get("local_path", "")))
        if path is None:
            status = "missing" if not Path(str(raw.get("local_path", ""))).exists() else "unsafe_path"
            counts["unsafe_path" if status == "unsafe_path" else "missing"] += 1
        else:
            actual_hash, actual_size = _sha256(path)
            if actual_hash == item["sha256"] and actual_size == item["size_bytes"]:
                status = "verified"
                counts["verified"] += 1
            else:
                status = "modified"
                counts["modified"] += 1
        results.append({
            "object_id": item["object_id"], "filename": item["filename"],
            "privacy": item["privacy"], "expected_sha256": item["sha256"],
            "integrity_status": status,
            "remote_copy_verified": False,
        })
    return {
        "status": "complete" if not (counts["missing"] or counts["modified"] or counts["unsafe_path"]) else "attention_required",
        "count": len(results), "counts": counts, "objects": results,
        "network_calls": False, "file_mutations": False,
        "uploads_enabled": False, "downloads_enabled": False,
    }


def build_recovery_plan(root: Path) -> dict[str, Any]:
    """Recommend restore only from an existing verified replica; transfer stays policy-gated."""
    from production.storage_replication import replica_inventory

    integrity = inspect_integrity(root)
    replicas = replica_inventory(root)["replicas"]
    actions = []
    for item in integrity["objects"]:
        status = item["integrity_status"]
        verified = [replica for replica in replicas
                    if replica.get("object_id") == item["object_id"]
                    and replica.get("status") == "verified"
                    and replica.get("sha256") == item["expected_sha256"]]
        if status == "verified":
            action = "no_action_local_copy_verified"
        elif verified:
            action = "restore_from_verified_replica_requires_transfer_authorization"
        elif status == "missing":
            action = "locate_original_or_verify_external_backup_manually"
        elif status == "modified":
            action = "quarantine_not_performed_compare_with_trusted_backup"
        else:
            action = "review_path_and_catalogue_permissions"
        actions.append({
            "object_id": item["object_id"], "filename": item["filename"],
            "integrity_status": status, "recommended_action": action,
            "verified_replica_providers": [replica["provider"] for replica in verified],
            "automated_restore_available": bool(verified),
        })
    return {
        "status": integrity["status"], "count": len(actions),
        "actions": actions, "verified_remote_replicas": sum(
            len(item["verified_replica_providers"]) for item in actions),
        "automatic_recovery_enabled": False,
        "network_calls": False, "file_mutations": False,
        "paid_fallback": False,
        "message": "Verified replicas can be identified as recovery sources. Actual restoration remains blocked by the USD $0 transfer lock and never overwrites existing files.",
    }
