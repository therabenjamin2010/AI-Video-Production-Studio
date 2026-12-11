import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quality.assembly_quality import audit_assembled_film


class AssemblyQualityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.film = self.root / "build/scene-to-shot/demo/final_film.mp4"
        self.film.parent.mkdir(parents=True)
        self.film.write_bytes(b"mp4")
        self.plan = {"canvas": {"width": 1920, "height": 1080, "fps": 24},
            "duration_seconds": 10, "segments": [{"shot_id": "s1"}],
            "summary": {"still_placeholders": 0}}

    def tearDown(self):
        self.temp.cleanup()

    @patch("quality.assembly_quality.inspect_video", return_value={"status": "inspected",
        "width": 1920, "height": 1080, "frame_rate": "24/1", "duration_seconds": 10,
        "audio_stream_present": False, "issues": []})
    def test_without_observations_requires_visual_review(self, video):
        report = audit_assembled_film(self.root, "demo", self.plan, self.film)
        self.assertEqual(report["status"], "review_required")
        self.assertIn("visual_continuity_not_observed", [x["code"] for x in report["issues"]])
        self.assertTrue((self.film.parent / "assembly-quality-report.json").is_file())

    @patch("quality.assembly_quality.inspect_video", return_value={"status": "inspected",
        "width": 1920, "height": 1080, "frame_rate": "24/1", "duration_seconds": 10,
        "audio_stream_present": False, "issues": []})
    def test_valid_observations_can_pass_metadata_continuity(self, video):
        observations = {"observation_source": "human_review", "shots": [
            {"shot_id": "s1", "sequence": 1,
             "expected_entities": [{"entity_id": "hero", "wardrobe": "blue"}],
             "observed_entities": [{"entity_id": "hero", "wardrobe": "blue"}]}]}
        path = self.root / "observations.json"
        path.write_text(json.dumps(observations))
        report = audit_assembled_film(self.root, "demo", self.plan, self.film,
            continuity_observations_file="observations.json")
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["continuity"]["summary"]["pass_count"], 1)

    @patch("quality.assembly_quality.inspect_video", return_value={"status": "inspected",
        "width": 1280, "height": 720, "frame_rate": "30/1", "duration_seconds": 8,
        "audio_stream_present": False, "issues": []})
    def test_canvas_fps_mismatch_is_error_and_duration_is_warning(self, video):
        report = audit_assembled_film(self.root, "demo", self.plan, self.film)
        self.assertEqual(report["status"], "failed")
        codes = [x["code"] for x in report["issues"]]
        self.assertIn("assembled_canvas_mismatch", codes)
        self.assertIn("assembled_frame_rate_mismatch", codes)
        self.assertIn("assembled_duration_mismatch", codes)

    @patch("quality.assembly_quality.inspect_audio", return_value={"status": "inspected",
        "duration_seconds": 8.0, "issues": []})
    @patch("quality.assembly_quality.inspect_video", return_value={"status": "inspected",
        "width": 1920, "height": 1080, "frame_rate": "24/1", "duration_seconds": 10,
        "audio_stream_present": True, "issues": []})
    def test_audio_duration_mismatch_requires_review(self, video, audio):
        audio_file = self.root / "build/audio/final_mix.wav"
        audio_file.parent.mkdir(parents=True)
        audio_file.write_bytes(b"wav")
        plan = dict(self.plan, audio_file="build/audio/final_mix.wav")
        observations = {"observation_source": "human_review", "shots": [
            {"shot_id": "s1", "sequence": 1,
             "expected_entities": [{"entity_id": "hero", "wardrobe": "blue"}],
             "observed_entities": [{"entity_id": "hero", "wardrobe": "blue"}]}]}
        path = self.root / "observations.json"
        path.write_text(json.dumps(observations))
        report = audit_assembled_film(self.root, "demo", plan, self.film,
            continuity_observations_file="observations.json")
        self.assertEqual(report["status"], "review_required")
        issue = next(x for x in report["issues"] if x["code"] == "assembled_audio_duration_mismatch")
        self.assertEqual(issue["expected_seconds"], 10)
        self.assertEqual(issue["actual_seconds"], 8.0)

    @patch("quality.assembly_quality.inspect_video", return_value={"status": "inspected",
        "width": 1920, "height": 1080, "frame_rate": "24/1", "duration_seconds": 10,
        "audio_stream_present": True, "audio_stream": {"duration_seconds": 9.0}, "issues": []})
    def test_embedded_audio_duration_mismatch_requires_review(self, video):
        observations = {"observation_source": "human_review", "shots": [
            {"shot_id": "s1", "sequence": 1,
             "expected_entities": [{"entity_id": "hero", "wardrobe": "blue"}],
             "observed_entities": [{"entity_id": "hero", "wardrobe": "blue"}]}]}
        path = self.root / "observations.json"
        path.write_text(json.dumps(observations))
        report = audit_assembled_film(self.root, "demo", self.plan, self.film,
            continuity_observations_file="observations.json")
        self.assertEqual(report["status"], "review_required")
        issue = next(x for x in report["issues"] if x["code"] == "embedded_audio_duration_mismatch")
        self.assertEqual(issue["expected_seconds"], 10)
        self.assertEqual(issue["actual_seconds"], 9.0)

    def test_rejects_output_outside_project_root(self):
        with tempfile.TemporaryDirectory() as outside:
            path = Path(outside) / "film.mp4"
            path.write_bytes(b"mp4")
            with self.assertRaisesRegex(ValueError, "inside"):
                audit_assembled_film(self.root, "demo", self.plan, path)


if __name__ == "__main__":
    unittest.main()
