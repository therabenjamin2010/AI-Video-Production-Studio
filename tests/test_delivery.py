import tempfile
import unittest
from pathlib import Path
from production.delivery import build_delivery_manifest, standard_delivery_assets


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
        self.assertEqual(report["project"]["required_roles"], [])

    def test_missing_file_blocks_release(self):
        report = build_delivery_manifest({}, [{"asset_id": "master", "path": "missing.mp4"}])
        self.assertEqual(report["release_status"], "blocked")
        self.assertEqual(report["summary"]["missing_count"], 1)

    def test_parent_traversal_path_blocks_release_without_reading_external_file(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            external = Path(outside) / "private.txt"
            external.write_text("not a project deliverable", encoding="utf-8")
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


    def test_missing_required_release_roles_block_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            master = Path(tmp) / "master.mp4"
            master.write_bytes(b"master")
            report = build_delivery_manifest(
                {"required_roles": ["film_master", "vertical_export", "subtitle_file"]},
                [{"asset_id": "master", "path": "master.mp4", "role": "film_master"}],
                tmp)
        self.assertEqual(report["release_status"], "blocked")
        self.assertEqual(report["summary"]["missing_required_roles"],
                         ["subtitle_file", "vertical_export"])
        missing = [issue for issue in report["issues"]
                   if issue["code"] == "required_delivery_role_missing"]
        self.assertEqual(len(missing), 2)

    def test_required_roles_must_be_a_list_of_nonempty_strings(self):
        with self.assertRaises(ValueError):
            build_delivery_manifest({"required_roles": "film_master"},
                                    [{"asset_id": "a", "path": "missing"}])

    def test_missing_required_role_is_not_satisfied_by_missing_asset(self):
        report = build_delivery_manifest(
            {"required_roles": ["film_master"]},
            [{"asset_id": "master", "path": "missing.mp4", "role": "film_master"}])
        self.assertEqual(report["release_status"], "blocked")
        self.assertEqual(report["summary"]["missing_required_roles"], ["film_master"])


    def test_standard_inventory_includes_all_release_roles_even_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            assets = standard_delivery_assets(tmp)
            report = build_delivery_manifest(
                {"required_roles": [item["role"] for item in assets]}, assets, tmp)
        self.assertEqual(len(assets), 8)
        self.assertEqual(report["release_status"], "blocked")
        self.assertEqual(report["summary"]["missing_count"], 8)
        self.assertIn("vertical_export", report["summary"]["missing_required_roles"])

    def test_standard_inventory_accepts_path_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            master = Path(tmp) / "master-final.mp4"
            master.write_bytes(b"film")
            assets = standard_delivery_assets(tmp, {"film_master": "master-final.mp4"})
        self.assertEqual(assets[0]["path"], "master-final.mp4")
        self.assertEqual(assets[0]["role"], "film_master")

    def test_standard_inventory_rejects_unknown_role_override(self):
        with self.assertRaisesRegex(ValueError, "unknown standard delivery role"):
            standard_delivery_assets(".", {"poster": "poster.png"})

if __name__ == "__main__":
    unittest.main()
