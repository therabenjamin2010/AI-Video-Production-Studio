"""Read-only Runpod REST API v2 adapter.

All outbound calls are GET requests to the fixed Runpod API origin. This module
cannot create, update, stop, terminate, attach, detach, or submit paid resources.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

BASE = "https://api.runpod.io/v2"
MAX_RESPONSE_BYTES = 4 * 1024 * 1024


class RunpodReadOnlyError(RuntimeError):
    pass


def _api_key() -> str:
    return os.environ.get("RUNPOD_API_KEY", "").strip()


def _get(path: str, api_key: str | None = None) -> Any:
    if not path.startswith("/") or ".." in path or "?" in path or "#" in path:
        raise ValueError("invalid Runpod API path")
    key = api_key if api_key is not None else _api_key()
    if not key:
        raise RunpodReadOnlyError("RUNPOD_API_KEY is not configured in the Studio server environment")
    request = urllib.request.Request(
        BASE + path,
        headers={"Authorization": "Bearer " + key, "Accept": "application/json",
                 "User-Agent": "AI-Video-Production-Studio"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            if response.geturl().split("/", 3)[:3] != ["https:", "", "api.runpod.io"]:
                raise RunpodReadOnlyError("Runpod API redirected to an unexpected host")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise RunpodReadOnlyError("Runpod rejected the configured API key (401).") from exc
        if exc.code == 403:
            raise RunpodReadOnlyError("Runpod API key lacks the required read permission (403).") from exc
        if exc.code == 429:
            raise RunpodReadOnlyError("Runpod API rate limit reached; retry later (429).") from exc
        raise RunpodReadOnlyError(f"Runpod read request failed (HTTP {exc.code}).") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RunpodReadOnlyError("Runpod API could not be reached; check network access and retry.") from exc
    if len(raw) > MAX_RESPONSE_BYTES:
        raise RunpodReadOnlyError("Runpod response exceeded the safe size limit.")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RunpodReadOnlyError("Runpod returned invalid JSON.") from exc


def _items(payload: Any, key: str) -> list[dict[str, Any]]:
    values = payload.get(key, []) if isinstance(payload, dict) else []
    return [x for x in values if isinstance(x, dict)] if isinstance(values, list) else []


def inspect_account(api_key: str | None = None) -> dict[str, Any]:
    account = _get("/account", api_key)
    balance = _get("/billing/balance", api_key)
    return {
        "account": {"id": account.get("id"), "email": account.get("email")},
        "billing": {"balance_amount": balance.get("balanceAmount"),
                    "billing_mode": balance.get("billingMode")},
    }


def inspect_workers(api_key: str | None = None) -> list[dict[str, Any]]:
    pods = _items(_get("/pods", api_key), "pods")
    safe = []
    for pod in pods:
        gpu = pod.get("gpu") if isinstance(pod.get("gpu"), dict) else {}
        mounts = pod.get("mounts") if isinstance(pod.get("mounts"), dict) else {}
        safe.append({
            "id": pod.get("id"), "name": pod.get("name"), "status": pod.get("status"),
            "gpu": {"id": gpu.get("id"), "count": gpu.get("count"),
                    "memory_gb": gpu.get("memory")},
            "cost_per_hour_usd": pod.get("cost"),
            "data_center": pod.get("dataCenterId"),
            "persistent_mount": mounts.get("persistent"),
            "available_actions": [x for x in pod.get("actions", []) if x in {"stop", "restart", "terminate"}],
            "control_mode": "read_only",
        })
    return safe


def inspect_volumes(api_key: str | None = None) -> list[dict[str, Any]]:
    volumes = _items(_get("/network-volumes", api_key), "networkVolumes")
    return [{"id": v.get("id"), "name": v.get("name"), "size_gb": v.get("size"),
             "data_center": v.get("dataCenter"), "storage_tier": v.get("type"),
             "control_mode": "read_only"} for v in volumes]


def inspect_gpu_catalog(api_key: str | None = None) -> list[dict[str, Any]]:
    gpus = _items(_get("/catalog/gpus", api_key), "gpus")
    result = []
    for gpu in gpus:
        price = gpu.get("price") if isinstance(gpu.get("price"), dict) else {}
        result.append({"id": gpu.get("id"), "name": gpu.get("name"),
                       "memory_gb": gpu.get("memory"), "availability": gpu.get("availability"),
                       "secure_usd_per_hour": price.get("secure"),
                       "community_usd_per_hour": price.get("community"),
                       "serverless_usd_per_hour": price.get("serverless")})
    return result


def inspect_readiness() -> dict[str, Any]:
    if not _api_key():
        return {"connected": False, "status": "credentials_not_configured",
                "message": "Set RUNPOD_API_KEY in the Studio server's secret environment to enable read-only checks.",
                "api_version": "v2", "write_operations_enabled": False}
    return {"connected": True, "status": "credentials_available",
            "message": "Credential detected. Use the read-only inspection action to query account, billing, workers, volumes and GPU catalog.",
            "api_version": "v2", "write_operations_enabled": False}


def inspect_cloud_resources() -> dict[str, Any]:
    """Fetch only read-only account, billing, pod, volume and GPU catalog data."""
    account = inspect_account()
    workers = inspect_workers()
    volumes = inspect_volumes()
    gpus = inspect_gpu_catalog()
    return {
        "connected": True, "api_version": "v2",
        "account": account["account"], "billing": account["billing"],
        "workers": workers, "volumes": volumes, "gpu_catalog": gpus,
        "counts": {"workers": len(workers), "volumes": len(volumes), "gpu_types": len(gpus)},
        "safety": {"http_methods_used": ["GET"], "provisioning": False,
                   "worker_mutations": False, "volume_mutations": False,
                   "paid_jobs_submitted": False},
    }


def verify_volume_attachment(volume_id: str, workers: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Report whether a selected known volume is visibly mounted; never attach it."""
    if not volume_id or len(volume_id) > 128:
        raise ValueError("a valid existing volume ID is required")
    volumes = inspect_volumes()
    volume = next((v for v in volumes if v["id"] == volume_id), None)
    if not volume:
        return {"status": "not_found", "volume_id": volume_id, "attached": False,
                "message": "Volume is not present in the authenticated account."}
    pods = workers if workers is not None else inspect_workers()
    # Runpod pod-list response reports persistent mount size/path but does not
    # consistently expose a volume ID. Never infer identity from size/path.
    return {"status": "inventory_verified", "volume": volume, "attached": None,
            "matching_workers": [],
            "message": "Volume exists. Runpod's pod inventory does not prove this volume ID is attached; no attachment is attempted.",
            "safety": {"attach_mutation_performed": False}}
