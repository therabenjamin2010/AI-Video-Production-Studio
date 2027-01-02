import hashlib
import tempfile
import unittest
from pathlib import Path

from production.storage_orchestrator import register_object
from production.storage_sync import inspect_integrity, build_recovery_plan


class StorageSyncTests(unittest.TestCase):
    def test_verified_file_and_recovery_plan_are_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            asset = root / "assets" / "scene.bin"
            asset.parent.mkdir()
            asset.write_bytes(b"studio asset")
            register_object(root, local_path=str(asset), file_role="private_asset", privacy="private")
            before = asset.read_bytes()
            report = inspect_integrity(root)
            self.assertEqual(report["counts"]["verified"], 1)
            self.assertEqual(report["objects"][0]["integrity_status"], "verified")
            plan = build_recovery_plan(root)
            self.assertFalse(plan["automatic_recovery_enabled"])
            self.assertFalse(plan["file_mutations"])
            self.assertEqual(asset.read_bytes(), before)

    def test_modified_file_is_flagged_without_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            asset = root / "scene.bin"
            asset.write_bytes(b"original")
            register_object(root, local_path=str(asset), file_role="private_asset", privacy="private")
            asset.write_bytes(b"changed")
            report = inspect_integrity(root)
            self.assertEqual(report["counts"]["modified"], 1)
            plan = build_recovery_plan(root)
            self.assertIn("compare_with_trusted_backup", plan["actions"][0]["recommended_action"])
            self.assertEqual(asset.read_bytes(), b"changed")

    def test_missing_file_is_reported_and_not_recreated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            asset = root / "gone.bin"
            asset.write_bytes(b"gone")
            register_object(root, local_path=str(asset), file_role="private_asset", privacy="private")
            asset.unlink()
            report = inspect_integrity(root)
            self.assertEqual(report["counts"]["missing"], 1)
            self.assertFalse(report["downloads_enabled"])

    def test_symlink_escape_is_never_followed(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            root, external = Path(tmp), Path(outside)
            asset = root / "asset.bin"
            asset.write_bytes(b"safe")
            register_object(root, local_path=str(asset), file_role="private_asset", privacy="private")
            external_file = external / "secret.bin"
            external_file.write_bytes(b"secret")
            asset.unlink()
            asset.symlink_to(external_file)
            report = inspect_integrity(root)
            self.assertEqual(report["counts"]["unsafe_path"], 1)
            self.assertFalse(report["network_calls"])


if __name__ == "__main__":
    unittest.main()
