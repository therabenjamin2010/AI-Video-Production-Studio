import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from production.exports import render_exports, inspect_export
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


    @patch("production.exports.shutil.which", return_value="/usr/bin/ffprobe")
    @patch("production.exports.subprocess.run")
    def test_export_probe_verifies_exact_profile_dimensions_and_fps(self, run, which):
        run.return_value.returncode = 0
        run.return_value.stderr = ""
        run.return_value.stdout = '{"format":{"duration":"12.0"},"streams":[{"codec_type":"video","width":1080,"height":1920,"avg_frame_rate":"30/1"},{"codec_type":"audio"}]}'
        report = inspect_export(Path("vertical.mp4"), "vertical_1080p")
        self.assertEqual(report["width"], 1080)
        self.assertEqual(report["height"], 1920)
        self.assertEqual(report["frame_rate"], "30/1")
        self.assertTrue(report["audio_stream_present"])

    @patch("production.exports.shutil.which", return_value="/usr/bin/ffprobe")
    @patch("production.exports.subprocess.run")
    def test_export_probe_rejects_wrong_dimensions(self, run, which):
        run.return_value.returncode = 0
        run.return_value.stderr = ""
        run.return_value.stdout = '{"format":{"duration":"12.0"},"streams":[{"codec_type":"video","width":1280,"height":720,"avg_frame_rate":"30/1"}]}'
        with self.assertRaisesRegex(RuntimeError, "dimensions mismatch"):
            inspect_export(Path("vertical.mp4"), "vertical_1080p")

    @patch("production.exports.shutil.which", return_value=None)
    def test_export_probe_requires_ffprobe(self, which):
        with self.assertRaisesRegex(RuntimeError, "ffprobe is required"):
            inspect_export(Path("vertical.mp4"), "vertical_1080p")

if __name__ == "__main__":
    unittest.main()
