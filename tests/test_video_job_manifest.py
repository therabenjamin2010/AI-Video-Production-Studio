import json
import tempfile
import unittest
from pathlib import Path
from production.video_job_manifest import export_video_job_manifest

class VideoJobManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        folder = self.root / "build/generation-jobs"
        folder.mkdir(parents=True)
        video = self.root / "build/generated_video/shot-01.mp4"
        video.parent.mkdir(parents=True)
        video.write_bytes(b"verified-video-test-file")
        record = {
            "job_id": "film-video-shot-01", "engine": "video", "project_id": "film",
            "scene_id": "scene-01", "shot_id": "shot-01", "status": "succeeded",
            "updated_at": "2026-12-08T12:00:00Z", "prompt": "A cinematic tracking shot",
            "request": {"width": 832, "height": 480, "fps": 16, "duration_seconds": 4, "seed": 12},
            "shot_metadata": {"reference_image_filename": "shot-01.png"},
            "result": {"local_output": str(video)}
        }
        (folder / "film-video-shot-01.json").write_text(json.dumps(record))

    def tearDown(self):
        self.temp.cleanup()

    def test_exports_only_locally_verified_video_output_as_success(self):
        result = export_video_job_manifest(self.root, project_id="film")
        doc = result["manifest"]
        self.assertEqual(doc["succeeded_count"], 1)
        self.assertEqual(doc["results"][0]["status"], "succeeded")
        self.assertTrue(Path(doc["results"][0]["output_uri"]).is_file())
        self.assertEqual(doc["requests"][0]["reference_image_filename"], "shot-01.png")
        self.assertTrue((self.root / result["output_path"]).is_file())
        saved = json.loads((self.root / result["output_path"]).read_text())
        self.assertEqual(saved["succeeded_count"], 1)

    def test_missing_video_file_is_not_reported_as_success(self):
        (self.root / "build/generated_video/shot-01.mp4").unlink()
        result = export_video_job_manifest(self.root, project_id="film")
        self.assertEqual(result["manifest"]["succeeded_count"], 0)
        self.assertEqual(result["manifest"]["results"][0]["status"], "failed")
        self.assertIsNone(result["manifest"]["results"][0]["output_uri"])

    def test_rejects_path_traversal(self):
        with self.assertRaisesRegex(ValueError, "safe project-relative"):
            export_video_job_manifest(self.root, output_path="../outside.json")

if __name__ == "__main__":
    unittest.main()
