import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.storage_orchestrator import plan_storage, provider_status, read_catalogue, register_object


class StoragePlanningTests(unittest.TestCase):
    def test_public_models_route_only_with_explicit_license_permission(self):
        with self.assertRaises(ValueError):
            plan_storage(file_role="model", privacy="public", size_bytes=1)
        result = plan_storage(file_role="model", privacy="public", size_bytes=100,
                              license_allows_public=True)
        self.assertEqual(result["selected_provider"], "huggingface_public")
        self.assertFalse(result["upload_performed"])

    def test_private_project_never_routes_to_public_hub(self):
        result = plan_storage(file_role="project", privacy="private", size_bytes=10)
        self.assertEqual(result["selected_provider"], "huggingface_private")
        self.assertNotIn("huggingface_public", result["candidate_providers"])

    def test_small_metadata_prefers_r2_without_assuming_quota(self):
        result = plan_storage(file_role="metadata", privacy="private", size_bytes=50)
        self.assertEqual(result["selected_provider"], "cloudflare_r2")
        self.assertTrue(result["requires_quota_check"])
        self.assertFalse(result["paid_fallback"])

    def test_outputs_are_not_sent_to_public_services(self):
        result = plan_storage(file_role="output", privacy="private", size_bytes=10_000)
        self.assertEqual(result["selected_provider"], "backblaze_b2")
        self.assertNotEqual(result["selected_provider"], "huggingface_public")

    def test_manual_archive_is_never_automated(self):
        result = plan_storage(file_role="bulk_archive", privacy="private", size_bytes=10)
        self.assertIsNone(result["selected_provider"])
        self.assertEqual(result["manual_archive_options"],
                         ["terabox_manual", "deepstorage_manual"])

    def test_invalid_privacy_and_provider_are_rejected(self):
        with self.assertRaises(ValueError):
            plan_storage(file_role="metadata", privacy="world", size_bytes=1)
        with self.assertRaises(ValueError):
            plan_storage(file_role="metadata", privacy="private", size_bytes=1,
                         preferred="made_up")

    def test_provider_status_never_enables_network_operations(self):
        with patch.dict("os.environ", {"R2_ACCESS_KEY_ID": "fake-secret"}):
            status = provider_status()
        self.assertTrue(status["providers"]["cloudflare_r2"]["configured"])
        self.assertFalse(status["providers"]["cloudflare_r2"]["operational"])
        self.assertFalse(status["uploads_enabled"])
        self.assertNotIn("fake-secret", json.dumps(status))

    def test_register_existing_file_hashes_and_catalogues_without_upload(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "scene.json"
            source.write_text('{"scene":1}', encoding="utf-8")
            result = register_object(root, local_path=str(source), file_role="metadata",
                                     privacy="private")
            self.assertEqual(result["status"], "registered_locally_only")
            self.assertFalse(result["safety"]["upload"])
            catalogue = json.loads((root / result["catalogue"]).read_text())
            self.assertEqual(len(catalogue["objects"]), 1)
            self.assertEqual(catalogue["objects"][0]["sha256"], result["object"]["sha256"])


    def test_catalogue_reader_returns_safe_empty_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = read_catalogue(Path(tmp))
            self.assertEqual(result["status"], "empty")
            self.assertEqual(result["count"], 0)
            self.assertNotIn("local_path", json.dumps(result))

    def test_catalogue_reader_hides_local_paths_and_summarizes_registered_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "private-project.mp4"
            source.write_bytes(b"video-data")
            register_object(root, local_path=str(source), file_role="output",
                            privacy="private")
            result = read_catalogue(root)
            self.assertEqual(result["count"], 1)
            self.assertEqual(result["privacy_counts"]["private"], 1)
            self.assertEqual(result["objects"][0]["filename"], "private-project.mp4")
            self.assertEqual(result["objects"][0]["selected_provider"], "backblaze_b2")
            self.assertNotIn(str(root), json.dumps(result))
            self.assertNotIn("local_path", json.dumps(result))
            self.assertFalse(result["uploads_enabled"])

    def test_catalogue_reader_rejects_symlinked_catalogue(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "outside.json"
            target.write_text('{"schema_version":1,"objects":[]}', encoding="utf-8")
            catalogue_dir = root / "build" / "storage"
            catalogue_dir.mkdir(parents=True)
            link = catalogue_dir / "catalogue.json"
            try:
                link.symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are unavailable on this platform")
            with self.assertRaises(ValueError):
                read_catalogue(root)

    def test_public_catalogue_requires_license_identifier(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "model.bin"
            source.write_bytes(b"model")
            with self.assertRaises(ValueError):
                register_object(root, local_path=str(source), file_role="model",
                                privacy="public", license_allows_public=True)


if __name__ == "__main__":
    unittest.main()
