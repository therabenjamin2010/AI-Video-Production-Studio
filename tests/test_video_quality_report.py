import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.video_quality_report import inspect_video


class VideoQualityReportTests(unittest.TestCase):
    @patch("scripts.video_quality_report._run")
    def test_reports_stream_metadata_and_requires_human_review(self, run):
        run.side_effect = [
            json.dumps({
                "format": {"format_name": "mov,mp4,m4a", "duration": "2.0"},
                "streams": [{
                    "codec_type": "video", "codec_name": "h264",
                    "width": 1280, "height": 720, "avg_frame_rate": "24/1",
                    "nb_read_frames": "48", "pix_fmt": "yuv420p"
                }, {"codec_type": "audio", "codec_name": "aac"}]
            }),
            ""
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "clip.mp4"
            path.write_bytes(b"not-empty")
            report = inspect_video(path)
        self.assertEqual(report["technical_probe"]["frame_count"], 48)
        self.assertEqual(report["technical_probe"]["audio_streams"], 1)
        self.assertEqual(report["status"], "technical_checks_passed_review_required")
        self.assertTrue(report["limitations"])
        self.assertEqual(run.call_count, 2)

    @patch("scripts.video_quality_report._run")
    def test_black_and_freeze_intervals_are_warnings_not_quality_score(self, run):
        run.side_effect = [
            json.dumps({
                "format": {"duration": "1.0"},
                "streams": [{
                    "codec_type": "video", "width": 320, "height": 240,
                    "nb_read_frames": "24"
                }]
            }),
            "[blackdetect] black_start:0.1 black_end:0.4 black_duration:0.3\n"
            "[freezedetect] freeze_start:0.2\n[freezedetect] freeze_end:0.8\n"
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "clip.mp4"
            path.write_bytes(b"x")
            report = inspect_video(path)
        self.assertIn("black_intervals_detected", report["warnings"])
        self.assertIn("possible_frozen_intervals_detected", report["warnings"])
        self.assertIn("low_resolution_for_general_delivery", report["warnings"])
        self.assertNotIn("quality_score", report)


if __name__ == "__main__":
    unittest.main()
