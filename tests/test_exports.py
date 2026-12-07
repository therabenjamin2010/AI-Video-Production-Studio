import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from production.exports import render_exports
from production.exports import build_export_command, build_export_plan


class ExportTests(unittest.TestCase):
    def test_all_default_profiles_planned(self):
        plan = build_export_plan("master.mp4", "build/exports")
        self.assertEqual(len(plan["exports"]), 3)
        self.assertEqual(plan["exports"][1]["spec"]["height"], 1920)

    def test_crop_mode_marks_reframing_review(self):
        plan = build_export_plan("master.mp4", "out", ["vertical_1080p"], "crop")
        self.assertTrue(plan["review_required"])
        self.assertIn("crop=1080:1920", " ".join(plan["exports"][0]["command"]))

    def test_unknown_profile_rejected(self):
        with self.assertRaises(ValueError):
            build_export_command("master.mp4", "out.mp4", "unknown")

    def test_export_requires_ffmpeg_to_create_nonempty_file(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "master.mp4"
            source.write_bytes(b"master")
            with patch("production.exports.subprocess.run", return_value=type(
                    "Completed", (), {"returncode": 0, "stderr": ""})()):
                with self.assertRaisesRegex(RuntimeError, "did not create a non-empty"):
                    render_exports(source, Path(directory) / "exports", ["square_1080p"])

    def test_pad_is_default_safe_fit(self):
        command = build_export_command("master.mp4", "out.mp4", "square_1080p")
        self.assertIn("force_original_aspect_ratio=decrease", " ".join(command))


if __name__ == "__main__":
    unittest.main()
