"""Provider adapters and replica-aware synchronization.

The adapters use Hugging Face Hub and S3-compatible SDKs when explicitly enabled.
Transfers are hard-disabled by ZERO_SPEND_LOCK and require a fresh free-quota
attestation plus a separate operator opt-in. No SDK is imported during planning.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from production.storage_orchestrator import ZERO_SPEND_LOCK, CATALOG_RELATIVE, PROVIDERS, read_catalogue

REPLICA_RELATIVE = Path("build/storage/replicas.json")
ATTESTATION_ENV = "STUDIO_STORAGE_FREE_QUOTA_ATTESTATION"
ENABLE_ENV = "STUDIO_ENABLE_FREE_STORAGE_TRANSFERS"


class StorageTransferBlocked(RuntimeError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _safe_root_file(root: Path, relative: Path) -> Path:
    base = root.resolve()
    current = base
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("storage metadata files must not be symlinks")
    resolved = current.resolve()
    if not resolved.is_relative_to(base):
        raise ValueError("storage metadata path escapes Studio root")
    return resolved


def _load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return default
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("storage metadata must be a JSON object")
    return data


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    os.replace(temporary, path)


def _attestation(provider: str, object_size: int) -> dict[str, Any]:
    raw = os.environ.get(ATTESTATION_ENV, "")
    if not raw:
        raise StorageTransferBlocked("No free-quota attestation is configured.")
    try:
        value = json.loads(raw)
        expires = datetime.fromisoformat(str(value["expires_at"]).replace("Z", "+00:00"))
        remaining = int(value["free_remaining_bytes"])
    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise StorageTransferBlocked("Free-quota attestation is invalid.") from exc
    if value.get("provider") != provider or value.get("billing_disabled") is not True:
        raise StorageTransferBlocked("Attestation does not certify this provider as free-only.")
    if expires.tzinfo is None or expires <= _now():
        raise StorageTransferBlocked("Free-quota attestation has expired.")
    if remaining < object_size:
        raise StorageTransferBlocked("Attested free quota is insufficient for this object.")
    return {"expires_at": expires.isoformat(), "free_remaining_bytes": remaining}


def _authorize_transfer(provider: str, object_size: int) -> dict[str, Any]:
    # This constant is intentionally True in the shipped zero-budget build.
    if ZERO_SPEND_LOCK:
        raise StorageTransferBlocked("The Studio-wide USD $0 lock blocks all storage transfers.")
    if os.environ.get(ENABLE_ENV) != "true":
        raise StorageTransferBlocked("Free storage transfers have not been explicitly enabled.")
    if provider not in {"huggingface_public", "huggingface_private", "cloudflare_r2", "backblaze_b2"}:
        raise StorageTransferBlocked("This provider has no automated adapter.")
    return _attestation(provider, object_size)


class ProviderAdapter:
    provider: str

    def upload_and_verify(self, source: Path, object_record: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def download_and_verify(self, replica: dict[str, Any], destination: Path) -> dict[str, Any]:
        raise NotImplementedError


class HuggingFaceAdapter(ProviderAdapter):
    """Hugging Face Hub repository adapter; remote verification downloads and hashes."""

    def __init__(self, *, private: bool):
        self.provider = "huggingface_private" if private else "huggingface_public"
        self.private = private
        self.repo_id = os.environ.get("STUDIO_HF_PRIVATE_REPO" if private else "STUDIO_HF_PUBLIC_REPO", "")
        self.token = os.environ.get("HF_TOKEN", "")

    def _api(self):
        if not self.repo_id or not self.token:
            raise StorageTransferBlocked("Hugging Face repository and token are not configured.")
        try:
            from huggingface_hub import HfApi
        except ImportError as exc:
            raise StorageTransferBlocked("huggingface_hub is not installed.") from exc
        return HfApi(token=self.token)

    def upload_and_verify(self, source: Path, object_record: dict[str, Any]) -> dict[str, Any]:
        proof = _authorize_transfer(self.provider, int(object_record["size_bytes"]))
        if object_record["privacy"] == "public" and self.private:
            raise StorageTransferBlocked("Private assets cannot be uploaded to a public repository.")
        if object_record["privacy"] == "private" and not self.private:
            raise StorageTransferBlocked("Private assets cannot be uploaded to a public repository.")
        api = self._api()
        repo_type = "dataset"
        api.create_repo(repo_id=self.repo_id, repo_type=repo_type, private=self.private, exist_ok=True)
        remote_name = f"studio-assets/{object_record['object_id']}/{Path(object_record['filename']).name}"
        commit = api.upload_file(path_or_fileobj=str(source), path_in_repo=remote_name,
                                 repo_id=self.repo_id, repo_type=repo_type,
                                 commit_message="Studio verified asset replica")
        with tempfile.TemporaryDirectory(prefix="studio-hf-verify-") as tmp:
            from huggingface_hub import hf_hub_download
            downloaded = Path(hf_hub_download(repo_id=self.repo_id, filename=remote_name,
                                              repo_type=repo_type, token=self.token,
                                              local_dir=tmp))
            digest, size = _hash(downloaded)
        if digest != object_record["sha256"] or size != int(object_record["size_bytes"]):
            raise RuntimeError("Hugging Face remote read-back checksum verification failed.")
        return {"provider": self.provider, "repo_id": self.repo_id, "repo_type": repo_type,
                "remote_key": remote_name, "remote_version": str(getattr(commit, "oid", "") or ""),
                "sha256": digest, "size_bytes": size, "quota_attestation_expires_at": proof["expires_at"]}

    def download_and_verify(self, replica: dict[str, Any], destination: Path) -> dict[str, Any]:
        _authorize_transfer(self.provider, int(replica["size_bytes"]))
        api = self._api()
        with tempfile.TemporaryDirectory(prefix="studio-hf-restore-") as tmp:
            from huggingface_hub import hf_hub_download
            downloaded = Path(hf_hub_download(repo_id=replica["repo_id"], filename=replica["remote_key"],
                                              repo_type=replica["repo_type"], token=self.token,
                                              local_dir=tmp))
            digest, size = _hash(downloaded)
            if digest != replica["sha256"] or size != int(replica["size_bytes"]):
                raise RuntimeError("Hugging Face replica failed checksum verification.")
            destination.parent.mkdir(parents=True, exist_ok=True)
            staged = destination.with_name(destination.name + ".studio-restore.tmp")
            staged.write_bytes(downloaded.read_bytes())
            os.replace(staged, destination)
        return {"sha256": digest, "size_bytes": size, "restored": True}


class S3CompatibleAdapter(ProviderAdapter):
    """Cloudflare R2 or Backblaze B2 adapter using boto3 and read-back verification."""

    def __init__(self, provider: str):
        if provider not in {"cloudflare_r2", "backblaze_b2"}:
            raise ValueError("unsupported S3-compatible provider")
        self.provider = provider
        if provider == "cloudflare_r2":
            account = os.environ.get("R2_ACCOUNT_ID", "")
            self.endpoint = f"https://{account}.r2.cloudflarestorage.com" if account else ""
            self.access = os.environ.get("R2_ACCESS_KEY_ID", "")
            self.secret = os.environ.get("R2_SECRET_ACCESS_KEY", "")
            self.bucket = os.environ.get("R2_BUCKET", "")
            self.region = "auto"
        else:
            self.endpoint = os.environ.get("B2_S3_ENDPOINT", "")
            self.access = os.environ.get("B2_APPLICATION_KEY_ID", "")
            self.secret = os.environ.get("B2_APPLICATION_KEY", "")
            self.bucket = os.environ.get("B2_BUCKET", "")
            self.region = os.environ.get("B2_REGION", "us-west-004")

    def _client(self):
        if not all((self.endpoint, self.access, self.secret, self.bucket)):
            raise StorageTransferBlocked("S3-compatible endpoint, bucket and credentials are incomplete.")
        try:
            import boto3
        except ImportError as exc:
            raise StorageTransferBlocked("boto3 is not installed.") from exc
        return boto3.client("s3", endpoint_url=self.endpoint, aws_access_key_id=self.access,
                            aws_secret_access_key=self.secret, region_name=self.region)

    def upload_and_verify(self, source: Path, object_record: dict[str, Any]) -> dict[str, Any]:
        proof = _authorize_transfer(self.provider, int(object_record["size_bytes"]))
        client = self._client()
        key = f"studio-assets/{object_record['object_id']}/{Path(object_record['filename']).name}"
        client.upload_file(str(source), self.bucket, key,
                           ExtraArgs={"Metadata": {"studio-sha256": object_record["sha256"],
                                                   "studio-object-id": object_record["object_id"]}})
        head = client.head_object(Bucket=self.bucket, Key=key)
        if int(head.get("ContentLength", -1)) != int(object_record["size_bytes"]):
            raise RuntimeError("Remote object size verification failed.")
        with tempfile.TemporaryDirectory(prefix="studio-s3-verify-") as tmp:
            verify_path = Path(tmp) / "verify.bin"
            client.download_file(self.bucket, key, str(verify_path))
            digest, size = _hash(verify_path)
        if digest != object_record["sha256"] or size != int(object_record["size_bytes"]):
            raise RuntimeError("Remote read-back checksum verification failed.")
        return {"provider": self.provider, "bucket": self.bucket, "remote_key": key,
                "remote_version": str(head.get("VersionId") or head.get("ETag") or ""),
                "sha256": digest, "size_bytes": size,
                "quota_attestation_expires_at": proof["expires_at"]}

    def download_and_verify(self, replica: dict[str, Any], destination: Path) -> dict[str, Any]:
        _authorize_transfer(self.provider, int(replica["size_bytes"]))
        client = self._client()
        with tempfile.TemporaryDirectory(prefix="studio-s3-restore-") as tmp:
            staged_source = Path(tmp) / "restore.bin"
            client.download_file(replica["bucket"], replica["remote_key"], str(staged_source))
            digest, size = _hash(staged_source)
            if digest != replica["sha256"] or size != int(replica["size_bytes"]):
                raise RuntimeError("Remote replica failed checksum verification.")
            destination.parent.mkdir(parents=True, exist_ok=True)
            staged_target = destination.with_name(destination.name + ".studio-restore.tmp")
            staged_target.write_bytes(staged_source.read_bytes())
            os.replace(staged_target, destination)
        return {"sha256": digest, "size_bytes": size, "restored": True}


def adapter_for(provider: str) -> ProviderAdapter:
    if provider == "huggingface_public":
        return HuggingFaceAdapter(private=False)
    if provider == "huggingface_private":
        return HuggingFaceAdapter(private=True)
    if provider in {"cloudflare_r2", "backblaze_b2"}:
        return S3CompatibleAdapter(provider)
    raise StorageTransferBlocked("Provider is manual-only or unsupported for automated transfers.")


def _catalogue_records(root: Path) -> dict[str, dict[str, Any]]:
    path = _safe_root_file(root, CATALOG_RELATIVE)
    data = _load_json(path, {"schema_version": 1, "objects": []})
    return {str(item["object_id"]): item for item in data.get("objects", [])}


def _replica_state(root: Path) -> tuple[Path, dict[str, Any]]:
    path = _safe_root_file(root, REPLICA_RELATIVE)
    data = _load_json(path, {"schema_version": 1, "replicas": []})
    if data.get("schema_version") != 1 or not isinstance(data.get("replicas"), list):
        raise ValueError("replica registry is invalid or unsupported")
    return path, data


def replica_inventory(root: Path) -> dict[str, Any]:
    _, data = _replica_state(root)
    safe = []
    for item in data["replicas"]:
        safe.append({key: item.get(key) for key in (
            "replica_id", "object_id", "provider", "status", "sha256", "size_bytes",
            "verified_at", "remote_version", "privacy", "filename")})
    return {"status": "available" if safe else "empty", "count": len(safe), "replicas": safe,
            "remote_replicas_verified": sum(1 for x in safe if x["status"] == "verified"),
            "network_calls": False}


def build_sync_plan(root: Path) -> dict[str, Any]:
    catalogue = read_catalogue(root)
    _, replicas = _replica_state(root)
    known = {(x.get("object_id"), x.get("provider")) for x in replicas.get("replicas", [])
             if x.get("status") == "verified"}
    plans = []
    for item in catalogue["objects"]:
        provider = item.get("selected_provider")
        if not provider:
            state, reason = "no_provider", "No automated provider matches this asset."
        elif (item["object_id"], provider) in known:
            state, reason = "replica_verified", "A verified replica is already registered."
        else:
            state, reason = "blocked_pending_free_quota", "Provider quota, credentials and billing status are not verified; no transfer will start."
        plans.append({"object_id": item["object_id"], "filename": item["filename"],
                      "privacy": item["privacy"], "size_bytes": item["size_bytes"],
                      "sha256": item["sha256"], "provider": provider,
                      "sync_status": state, "reason": reason})
    return {"status": "planned_only", "count": len(plans), "objects": plans,
            "zero_spend_lock": ZERO_SPEND_LOCK, "transfers_enabled": False,
            "network_calls": False, "paid_fallback": False}


def replicate_object(root: Path, object_id: str, provider: str | None = None) -> dict[str, Any]:
    """Transfer one object only after hard policy and free-quota checks."""
    record = _catalogue_records(root).get(str(object_id))
    if not record:
        raise ValueError("unknown storage object_id")
    target = provider or record.get("placement", {}).get("selected_provider")
    if target not in PROVIDERS:
        raise ValueError("unknown storage provider")
    local = Path(str(record.get("local_path", "")))
    if local.is_symlink():
        raise ValueError("source asset cannot be a symlink")
    local = local.resolve(strict=True)
    if not local.is_file() or not local.is_relative_to(root.resolve()):
        raise ValueError("source asset must be a regular file inside Studio root")
    digest, size = _hash(local)
    if digest != record["sha256"] or size != int(record["size_bytes"]):
        raise ValueError("local source failed integrity verification")
    if record["privacy"] == "private" and target == "huggingface_public":
        raise ValueError("private asset cannot be replicated to public Hugging Face")
    adapter = adapter_for(target)
    remote = adapter.upload_and_verify(local, record)
    path, data = _replica_state(root)
    replica = {"replica_id": hashlib.sha256((object_id + target + remote["remote_key"]).encode()).hexdigest(),
               "object_id": object_id, "filename": record["filename"], "privacy": record["privacy"],
               "provider": target, "status": "verified", "sha256": digest, "size_bytes": size,
               "verified_at": _now().isoformat(), **remote}
    data["replicas"] = [x for x in data["replicas"]
                        if not (x.get("object_id") == object_id and x.get("provider") == target)]
    data["replicas"].append(replica)
    _write_json_atomic(path, data)
    return {"status": "replica_verified", "replica": {k: v for k, v in replica.items() if k not in {"bucket", "repo_id"}},
            "network_calls": True, "paid_fallback": False}


def restore_from_verified_replica(root: Path, object_id: str, provider: str,
                                  destination_relative: str | None = None) -> dict[str, Any]:
    """Restore only from a previously verified replica; never overwrite an existing file."""
    records = _catalogue_records(root)
    record = records.get(str(object_id))
    if not record:
        raise ValueError("unknown storage object_id")
    _, data = _replica_state(root)
    replica = next((x for x in data["replicas"] if x.get("object_id") == object_id
                    and x.get("provider") == provider and x.get("status") == "verified"), None)
    if not replica:
        raise StorageTransferBlocked("No verified replica exists for this object/provider.")
    if replica.get("sha256") != record.get("sha256") or int(replica.get("size_bytes", -1)) != int(record.get("size_bytes", -2)):
        raise StorageTransferBlocked("Replica metadata does not match the registered object's checksum and size.")
    if replica.get("privacy") != record.get("privacy"):
        raise StorageTransferBlocked("Replica privacy classification does not match the registered object.")
    root = root.resolve()
    destination = root / (destination_relative or Path(str(record["local_path"])).relative_to(root).as_posix())
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("restore destination already exists; automatic overwrite is forbidden")
    if not destination.resolve().is_relative_to(root):
        raise ValueError("restore destination escapes Studio root")
    result = adapter_for(provider).download_and_verify(replica, destination)
    return {"status": "restored_and_verified", "object_id": object_id,
            "filename": destination.name, "sha256": result["sha256"],
            "size_bytes": result["size_bytes"], "file_mutations": True,
            "paid_fallback": False}


def transfer_readiness() -> dict[str, Any]:
    configured = {name: bool(os.environ.get(env, "").strip()) for name, env in {
        "huggingface_public": "HF_TOKEN", "huggingface_private": "HF_TOKEN",
        "cloudflare_r2": "R2_ACCESS_KEY_ID", "backblaze_b2": "B2_APPLICATION_KEY_ID"}.items()}
    return {"zero_spend_lock": ZERO_SPEND_LOCK, "explicit_opt_in": os.environ.get(ENABLE_ENV) == "true",
            "quota_attestation_present": bool(os.environ.get(ATTESTATION_ENV)),
            "provider_credentials_detected": configured, "transfers_enabled": False,
            "reason": "The shipped zero-spend lock blocks all transfer operations. Free-tier quota cannot be independently confirmed by these APIs.",
            "network_calls": False, "paid_fallback": False}
