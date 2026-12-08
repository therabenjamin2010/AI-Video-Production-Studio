import tempfile
import unittest
from pathlib import Path

from production.demo import run_demo


class OfflineDemoTests(unittest.TestCase):
    def test_demo_runs_pipeline_and_labels_all_media_as_simulated(self):
        repository_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "offline-demo"
            # The demo intentionally writes inside the repository; use a temporary
            # directory under the repository so the path-safety check remains active.
            output = repository_root / "build" / "test-offline-demo"
            try:
                report = run_demo(repository_root, output)
                self.assertEqual(report["demo_mode"], "offline_simulation")
                self.assertFalse(report["real_ai_media_generated"])
                self.assertFalse(report["real_audio_generated"])
                self.assertGreater(report["completed_stage_count"], 0)
                self.assertEqual(report["video"]["simulated_count"],
                                 report["video"]["request_count"])
                self.assertEqual(report["video"]["succeeded_count"], 0)
                self.assertTrue((output / "offline_demo_report.md").is_file())
                self.assertEqual(report["storyboard"]["scene_count"], 2)
                self.assertFalse(report["storyboard"]["real_images_generated"])
                self.assertEqual(report["storyboard"]["audio_cue_count"], 6)
                self.assertTrue((output / "storyboard" / "storyboard_preview.html").is_file())
                self.assertIn("SIMULATED PLACEHOLDER", (output / "storyboard" / "scene-01-placeholder.svg").read_text(encoding="utf-8"))
                self.assertIn("video_approval", report["awaiting_approval"])
            finally:
                import shutil
                shutil.rmtree(output, ignore_errors=True)

    def test_demo_refuses_output_outside_repository(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, "inside the repository"):
                run_demo(Path(__file__).resolve().parents[1], Path(temporary) / "outside")


if __name__ == "__main__":
    unittest.main()
