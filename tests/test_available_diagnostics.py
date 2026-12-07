import json
import tempfile
import unittest
from pathlib import Path

from quality.available_diagnostics import run_available_diagnostics


class AvailableDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, path, value):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(value), encoding="utf-8")

    def test_missing_manifests_are_reported_as_skipped(self):
        result = run_available_diagnostics(self.root)
        self.assertEqual(result["completed_count"], 0)
        self.assertEqual(result["skipped_count"], 3)
        self.assertFalse(result["media_generation_performed"])
        self.assertFalse(result["automatic_regeneration_performed"])
        self.assertTrue(all(x.get("reason") for x in result["checks"]))

    def test_mock_manifests_are_reported_without_claiming_inference(self):
        self.write("keyframe_manifest.json", {"project_id": "p", "results": [
            {"asset_id": "still-1", "status": "simulated"}]})
        self.write("video_manifest_local.json", {"project_id": "p", "results": [
            {"asset_id": "clip-1", "status": "simulated"}]})
        result = run_available_diagnostics(self.root)
        self.assertEqual(result["completed_count"], 2)
        self.assertTrue((self.root / "build/shot_visual_qc_report.json").is_file())
        self.assertTrue((self.root / "build/video_qc_report.json").is_file())
        image_report = json.loads((self.root / "build/shot_visual_qc_report.json").read_text())
        self.assertFalse(image_report["semantic_visual_analysis_performed"])
        self.assertEqual(image_report["assets"][0]["status"], "not_inspected")
        self.assertFalse(result["checks"][0]["inference_performed"])

    def test_temporal_qc_is_skipped_without_manifest(self):
        result = run_available_diagnostics(self.root)
        temporal = next(x for x in result["checks"] if x["id"] == "temporal_motion_qc")
        self.assertEqual(temporal["status"], "skipped")
        self.assertIn("video_analysis_manifest", temporal["reason"])


    def test_discovers_manifests_inside_default_production_output_directory(self):
        self.write("build/shot_reference_map.json", {"project_id": "p", "results": [
            {"asset_id": "local-still", "status": "simulated"}]})
        self.write("build/video_manifest_local.json", {"project_id": "p", "results": [
            {"asset_id": "local-clip", "status": "simulated"}]})
        result = run_available_diagnostics(self.root)
        self.assertEqual(result["completed_count"], 2)
        image = next(x for x in result["checks"] if x["id"] == "technical_image_qc")
        video = next(x for x in result["checks"] if x["id"] == "technical_video_qc")
        self.assertEqual(image["manifest"], "build/shot_reference_map.json")
        self.assertEqual(video["manifest"], "build/video_manifest_local.json")
        self.assertTrue((self.root / "build/shot_visual_qc_report.json").is_file())
        self.assertTrue((self.root / "build/video_qc_report.json").is_file())


if __name__ == "__main__":
    unittest.main()
