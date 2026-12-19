import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from production.svd_xt_import import import_svd_xt_result


class SVDXTImportTests(unittest.TestCase):
    def test_imports_only_report_verified_mp4_into_standard_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = bytes([0, 0, 0, 28]) + b"ftypisom" + b"test-video-bytes"
            digest = hashlib.sha256(video).hexdigest()
            (root / "build/recovered").mkdir(parents=True)
            report = {
                "status": "inference_completed_visual_review_required",
                "model_id": "stabilityai/stable-video-diffusion-img2vid-xt-1-1",
                "video": {"bytes": len(video), "sha256": digest, "frames": 25,
                          "fps": 7, "width": 1024, "height": 576}
            }
            (root / "build/recovered/report.json").write_text(json.dumps(report))
            with zipfile.ZipFile(root / "build/recovered/bundle.zip", "w") as archive:
                archive.writestr("svd_xt_reference_25frames.mp4", video)

            result = import_svd_xt_result(root, "build/recovered/bundle.zip",
                "build/recovered/report.json", "film-1", "scene-1", "shot-1")

            self.assertEqual(result["status"], "imported_for_review")
            imported = root / result["video_file"]
            self.assertEqual(imported.read_bytes(), video)
            manifest = json.loads((root / result["manifest_file"]).read_text())
            self.assertEqual(manifest["backend"], "kaggle-svd-xt")
            self.assertEqual(manifest["results"][0]["status"], "succeeded")
            self.assertEqual(manifest["results"][0]["sha256"], digest)
            self.assertEqual(manifest["requests"][0]["shot_id"], "shot-1")

    def test_rejects_failed_inference_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bundle.zip").write_bytes(b"not-used")
            (root / "report.json").write_text(json.dumps({"status": "failed"}))
            with self.assertRaisesRegex(ValueError, "does not confirm"):
                import_svd_xt_result(root, "bundle.zip", "report.json", "film", "scene", "shot")


if __name__ == "__main__":
    unittest.main()
