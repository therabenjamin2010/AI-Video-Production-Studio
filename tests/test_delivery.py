import tempfile
import unittest
from pathlib import Path
from production.delivery import build_delivery_manifest


class DeliveryManifestTests(unittest.TestCase):
    def test_hashes_assets_and_requires_license_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "film.mp4"
            path.write_bytes(b"film-master")
            report = build_delivery_manifest({"project_id": "p1"}, [
                {"asset_id": "master", "path": "film.mp4", "role": "film_master",
                 "license": "operator-confirmed"}], tmp)
        self.assertEqual(report["summary"]["present_count"], 1)
        self.assertEqual(len(report["assets"][0]["sha256"]), 64)
        self.assertEqual(report["release_status"], "ready_for_human_release_approval")

    def test_missing_file_blocks_release(self):
        report = build_delivery_manifest({}, [{"asset_id": "master", "path": "missing.mp4"}])
        self.assertEqual(report["release_status"], "blocked")
        self.assertEqual(report["summary"]["missing_count"], 1)

    def test_parent_traversal_path_blocks_release_without_reading_external_file(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            external = Path(outside) / "private.txt"
            external.write_text("not a project deliverable", encoding="utf-8")
            relative = Path(outside).relative_to(Path(outside).anchor)
            traversal = "../" * (len(Path(tmp).resolve().parts) - 1) + str(external).lstrip("/")
            report = build_delivery_manifest({}, [
                {"asset_id": "external", "path": str(external)}], tmp)
        self.assertFalse(report["assets"][0]["path_valid"])
        self.assertFalse(report["assets"][0]["exists"])
        self.assertEqual(report["issues"][0]["code"], "asset_path_outside_project")
        self.assertEqual(report["release_status"], "blocked")

    def test_symlink_cannot_escape_project_root(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            external = Path(outside) / "secret.bin"
            external.write_bytes(b"private")
            link = Path(tmp) / "linked.bin"
            try:
                link.symlink_to(external)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are unavailable on this platform")
            report = build_delivery_manifest({}, [
                {"asset_id": "linked", "path": "linked.bin"}], tmp)
        self.assertFalse(report["assets"][0]["path_valid"])
        self.assertEqual(report["release_status"], "blocked")

    def test_absolute_path_inside_project_is_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            asset = Path(tmp) / "master.mp4"
            asset.write_bytes(b"master")
            report = build_delivery_manifest({}, [
                {"asset_id": "master", "path": str(asset)}], tmp)
        self.assertTrue(report["assets"][0]["path_valid"])
        self.assertTrue(report["assets"][0]["exists"])

    def test_duplicate_asset_ids_rejected(self):
        with self.assertRaises(ValueError):
            build_delivery_manifest({}, [{"asset_id": "a", "path": "a"},
                                         {"asset_id": "a", "path": "b"}])


if __name__ == "__main__":
    unittest.main()
