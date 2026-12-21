import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from production.wan21_two_shot_import import import_wan21_two_shot_result


class Wan21TwoShotImportTests(unittest.TestCase):
    def fixture(self, root):
        root.mkdir(parents=True, exist_ok=True)
        videos = {
            "shot-001.mp4": bytes([0, 0, 0, 28]) + b"ftypisom" + b"shot-one",
            "shot-002.mp4": bytes([0, 0, 0, 28]) + b"ftypisom" + b"shot-two",
        }
        shots = []
        for index, (name, data) in enumerate(videos.items(), 1):
            shots.append({
                "shot_id": f"shot-00{index}", "seed": 424241 + index,
                "file": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                "width": 832, "height": 480, "frames_decoded": 17,
                "generation_status": "passed",
            })
        report = {
            "video_generation_status": "passed",
            "live_schema_validation": True, "model_download_performed": True,
            "shot_generation_results": shots,
            "two_shot_master": {"source_hashes_distinct": True, "source_looping": False},
            "visual_review": {"human_visual_review_required": True},
        }
        report_path = root / "report.json"
        report_path.write_text(json.dumps(report))
        bundle_path = root / "bundle.zip"
        with zipfile.ZipFile(bundle_path, "w") as archive:
            for name, data in videos.items():
                archive.writestr(name, data)
        return report_path, bundle_path, report, videos

    def test_imports_two_verified_mp4s_into_standard_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report, bundle, _, videos = self.fixture(root)
            result = import_wan21_two_shot_result(root, "bundle.zip", "report.json", "film-1", "scene-1")
            self.assertEqual(result["status"], "imported_for_review")
            self.assertEqual(len(result["video_files"]), 2)
            for path in result["video_files"]:
                self.assertEqual((root / path).read_bytes(), videos[Path(path).name])
            manifest = json.loads((root / result["manifest_file"]).read_text())
            self.assertEqual(manifest["backend"], "kaggle-wan21-t4")
            self.assertEqual(manifest["succeeded_count"], 2)
            self.assertEqual({x["shot_id"] for x in manifest["requests"]}, {"shot-001", "shot-002"})
            self.assertTrue(any("identity is not guaranteed" in x for x in manifest["notes"]))

    def test_rejects_hash_mismatch_and_cleans_temporary_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report, bundle, data, _ = self.fixture(root)
            data["shot_generation_results"][0]["sha256"] = "0" * 64
            report.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "checksum"):
                import_wan21_two_shot_result(root, "bundle.zip", "report.json", "film", "scene")
            self.assertFalse(list((root / "build").rglob("*.tmp")))

    def test_rejects_duplicate_source_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report, bundle, data, _ = self.fixture(root)
            data["shot_generation_results"][1]["sha256"] = data["shot_generation_results"][0]["sha256"]
            report.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "distinct SHA-256"):
                import_wan21_two_shot_result(root, "bundle.zip", "report.json", "film", "scene")

    def test_rejects_failed_or_non_reviewable_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report, bundle, data, _ = self.fixture(root)
            data["video_generation_status"] = "failed"
            report.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "completed video inference"):
                import_wan21_two_shot_result(root, "bundle.zip", "report.json", "film", "scene")

    def test_refuses_to_overwrite_existing_shot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.fixture(root)
            dest = root / "build/scene-to-shot/film/wan21/shot-001.mp4"
            dest.parent.mkdir(parents=True)
            dest.write_bytes(b"keep me")
            with self.assertRaisesRegex(FileExistsError, "Refusing to overwrite"):
                import_wan21_two_shot_result(root, "bundle.zip", "report.json", "film", "scene")
            self.assertEqual(dest.read_bytes(), b"keep me")

    def test_rejects_archive_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.fixture(root)
            with zipfile.ZipFile(root / "bundle.zip", "a") as archive:
                archive.writestr("../escape.txt", "unsafe")
            with self.assertRaisesRegex(ValueError, "unsafe archive path"):
                import_wan21_two_shot_result(root, "bundle.zip", "report.json", "film", "scene")


if __name__ == "__main__":
    unittest.main()
