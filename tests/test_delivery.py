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

    def test_duplicate_asset_ids_rejected(self):
        with self.assertRaises(ValueError):
            build_delivery_manifest({}, [{"asset_id": "a", "path": "a"},
                                         {"asset_id": "a", "path": "b"}])


if __name__ == "__main__":
    unittest.main()
