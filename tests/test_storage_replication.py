import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.storage_orchestrator import register_object
from production.storage_replication import (
    StorageTransferBlocked, build_sync_plan, replica_inventory, replicate_object,
    restore_from_verified_replica, transfer_readiness, _authorize_transfer,
)


class StorageReplicationTests(unittest.TestCase):
    def test_sync_plan_never_contacts_providers_or_spends(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "metadata.json"
            source.write_text('{"ok":true}')
            register_object(root, local_path=str(source), file_role="metadata", privacy="private")
            plan = build_sync_plan(root)
            self.assertEqual(plan["objects"][0]["sync_status"], "blocked_pending_free_quota")
            self.assertFalse(plan["network_calls"])
            self.assertFalse(plan["transfers_enabled"])
            self.assertEqual(replica_inventory(root)["count"], 0)

    def test_zero_spend_lock_blocks_even_with_credentials_and_attestation(self):
        env = {
            "STUDIO_ENABLE_FREE_STORAGE_TRANSFERS": "true",
            "STUDIO_STORAGE_FREE_QUOTA_ATTESTATION": json.dumps({
                "provider": "cloudflare_r2", "free_remaining_bytes": 999999,
                "billing_disabled": True, "expires_at": "2099-01-01T00:00:00+00:00"}),
            "R2_ACCESS_KEY_ID": "dummy",
        }
        with patch.dict(os.environ, env):
            with self.assertRaises(StorageTransferBlocked):
                _authorize_transfer("cloudflare_r2", 10)
            self.assertFalse(transfer_readiness()["transfers_enabled"])

    def test_transfer_requires_fresh_matching_free_quota_attestation_when_lock_test_disabled(self):
        env = {
            "STUDIO_ENABLE_FREE_STORAGE_TRANSFERS": "true",
            "STUDIO_STORAGE_FREE_QUOTA_ATTESTATION": json.dumps({
                "provider": "cloudflare_r2", "free_remaining_bytes": 100,
                "billing_disabled": True, "expires_at": "2099-01-01T00:00:00+00:00"}),
        }
        with patch.dict(os.environ, env):
            with patch("production.storage_replication.ZERO_SPEND_LOCK", False):
                self.assertTrue(_authorize_transfer("cloudflare_r2", 50)["free_remaining_bytes"] == 100)
                with self.assertRaises(StorageTransferBlocked):
                    _authorize_transfer("cloudflare_r2", 101)
                with self.assertRaises(StorageTransferBlocked):
                    _authorize_transfer("backblaze_b2", 1)

    def test_replication_api_stays_blocked_and_does_not_create_replica(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "metadata.json"
            source.write_text('{"ok":true}')
            item = register_object(root, local_path=str(source), file_role="metadata", privacy="private")["object"]
            with self.assertRaises(StorageTransferBlocked):
                replicate_object(root, item["object_id"])
            self.assertEqual(replica_inventory(root)["count"], 0)

    def test_recovery_planner_can_identify_verified_replica_without_downloading(self):
        from production.storage_sync import build_recovery_plan
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "asset.bin"
            source.write_bytes(b"asset")
            item = register_object(root, local_path=str(source), file_role="private_asset",
                                   privacy="private")["object"]
            source.unlink()
            registry = root / "build" / "storage" / "replicas.json"
            registry.parent.mkdir(parents=True, exist_ok=True)
            registry.write_text(json.dumps({"schema_version": 1, "replicas": [{
                "replica_id": "replica-1", "object_id": item["object_id"],
                "filename": "asset.bin", "privacy": "private", "provider": "cloudflare_r2",
                "status": "verified", "sha256": item["sha256"], "size_bytes": item["size_bytes"]
            }]}))
            plan = build_recovery_plan(root)
            self.assertEqual(plan["verified_remote_replicas"], 1)
            self.assertEqual(plan["actions"][0]["verified_replica_providers"], ["cloudflare_r2"])
            self.assertFalse(plan["automatic_recovery_enabled"])
            self.assertFalse(plan["network_calls"])

    def test_s3_adapter_uploads_and_readback_verifies_with_mock_sdk(self):
        import shutil
        import sys
        import types
        from production.storage_replication import S3CompatibleAdapter

        class FakeClient:
            def __init__(self):
                self.objects = {}
            def upload_file(self, filename, bucket, key, ExtraArgs=None):
                self.objects[(bucket, key)] = (Path(filename).read_bytes(), ExtraArgs or {})
            def head_object(self, Bucket, Key):
                data, _ = self.objects[(Bucket, Key)]
                return {"ContentLength": len(data), "ETag": "mock-etag"}
            def download_file(self, bucket, key, filename):
                Path(filename).write_bytes(self.objects[(bucket, key)][0])

        fake_client = FakeClient()
        fake_boto = types.SimpleNamespace(client=lambda *args, **kwargs: fake_client)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.bin"
            source.write_bytes(b"mock provider payload")
            item = register_object(root, local_path=str(source), file_role="metadata",
                                   privacy="private")["object"]
            env = {"R2_ACCOUNT_ID": "account", "R2_ACCESS_KEY_ID": "key",
                   "R2_SECRET_ACCESS_KEY": "secret", "R2_BUCKET": "bucket"}
            with (patch.dict(os.environ, env), patch.dict(sys.modules, {"boto3": fake_boto}),
                  patch("production.storage_replication._authorize_transfer", return_value={"expires_at": "2099-01-01T00:00:00+00:00"})):
                result = S3CompatibleAdapter("cloudflare_r2").upload_and_verify(source, item)
                self.assertEqual(result["sha256"], item["sha256"])
                self.assertEqual(result["size_bytes"], item["size_bytes"])
                self.assertEqual(result["remote_key"], f"studio-assets/{item['object_id']}/source.bin")
                replica = {"bucket": "bucket", "remote_key": result["remote_key"],
                           "sha256": item["sha256"], "size_bytes": item["size_bytes"]}
                restored = root / "restored.bin"
                download = S3CompatibleAdapter("cloudflare_r2").download_and_verify(replica, restored)
                self.assertTrue(download["restored"])
                self.assertEqual(restored.read_bytes(), source.read_bytes())

    def test_restore_rejects_replica_metadata_not_matching_catalogue(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "asset.bin"
            source.write_bytes(b"expected")
            item = register_object(root, local_path=str(source), file_role="private_asset",
                                   privacy="private")["object"]
            registry = root / "build" / "storage" / "replicas.json"
            registry.parent.mkdir(parents=True, exist_ok=True)
            registry.write_text(json.dumps({"schema_version": 1, "replicas": [{
                "replica_id": "replica-1", "object_id": item["object_id"],
                "filename": "asset.bin", "privacy": "private", "provider": "cloudflare_r2",
                "status": "verified", "sha256": "0" * 64, "size_bytes": item["size_bytes"]
            }]}))
            with self.assertRaises(StorageTransferBlocked):
                restore_from_verified_replica(root, item["object_id"], "cloudflare_r2")

    def test_restore_requires_existing_verified_replica(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "metadata.json"
            source.write_text('{"ok":true}')
            item = register_object(root, local_path=str(source), file_role="metadata", privacy="private")["object"]
            source.unlink()
            with self.assertRaises(StorageTransferBlocked):
                restore_from_verified_replica(root, item["object_id"], "cloudflare_r2")


if __name__ == "__main__":
    unittest.main()
