import json
import tempfile
import unittest
from pathlib import Path

from production.shot_job_manifest import export_shot_job_manifest


class ShotJobManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "build/generation-jobs").mkdir(parents=True)
        image = self.root / "build/generated_images/shot-01.png"
        image.parent.mkdir(parents=True)
        image.write_bytes(b"verified-test-file")
        record = {
            "job_id": "film-shot-01", "engine": "image", "project_id": "film",
            "shot_id": "shot-01", "status": "succeeded", "updated_at": "2026-12-08T12:00:00Z",
            "prompt": "A cinematic shot", "request": {"width": 1280, "height": 720, "seed": 7},
            "shot_metadata": {"reference_asset_ids": ["hero-ref"]},
            "result": {"output_uri": "http://127.0.0.1:8188/view?filename=shot.png",
                       "local_output": {"path": "build/generated_images/shot-01.png"}}
        }
        (self.root / "build/generation-jobs/film-shot-01.json").write_text(json.dumps(record))

    def tearDown(self):
        self.temp.cleanup()

    def test_exports_only_locally_verified_success_as_success(self):
        result = export_shot_job_manifest(self.root, project_id="film")
        doc = result["manifest"]
        self.assertEqual(doc["verified_image_count"], 1)
        self.assertEqual(doc["results"][0]["status"], "succeeded")
        self.assertEqual(doc["requests"][0]["subject_id"], "shot-01")
        self.assertEqual(doc["requests"][0]["reference_asset_ids"], ["hero-ref"])
        self.assertTrue((self.root / result["output_path"]).is_file())

    def test_missing_local_file_is_not_reported_as_success(self):
        path = self.root / "build/generated_images/shot-01.png"
        path.unlink()
        result = export_shot_job_manifest(self.root, project_id="film")
        self.assertEqual(result["manifest"]["verified_image_count"], 0)
        self.assertEqual(result["manifest"]["results"][0]["status"], "failed")
        self.assertIsNone(result["manifest"]["results"][0]["output_uri"])

    def test_requires_project_selection_when_jobs_span_multiple_projects(self):
        other = json.loads((self.root / "build/generation-jobs/film-shot-01.json").read_text())
        other["job_id"] = "other-shot-01"
        other["project_id"] = "another-film"
        (self.root / "build/generation-jobs/other-shot-01.json").write_text(json.dumps(other))
        with self.assertRaisesRegex(ValueError, "multiple projects"):
            export_shot_job_manifest(self.root)

    def test_rejects_path_traversal(self):
        with self.assertRaisesRegex(ValueError, "safe project-relative"):
            export_shot_job_manifest(self.root, output_path="../outside.json")


if __name__ == "__main__":
    unittest.main()
