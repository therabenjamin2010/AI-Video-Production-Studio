import tempfile
import unittest
from pathlib import Path
from quality.subtitle_qc import inspect_srt


class SubtitleQCTests(unittest.TestCase):
    def test_valid_srt_cues_are_inspected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "captions.srt"
            path.write_text("1\n00:00:01,000 --> 00:00:02,500\nHello there.\n\n2\n00:00:03,000 --> 00:00:04,000\nGoodbye.\n", encoding="utf-8")
            report = inspect_srt(path)
        self.assertEqual(report["status"], "inspected")
        self.assertEqual(report["cue_count"], 2)

    def test_invalid_timestamp_and_empty_text_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "captions.srt"
            path.write_text("1\n00:99:01,000 --> 00:00:02,000\nText\n\n2\n00:00:03,000 --> 00:00:04,000\n   \n", encoding="utf-8")
            report = inspect_srt(path)
        codes = {item["code"] for item in report["issues"]}
        self.assertEqual(report["status"], "failed")
        self.assertIn("subtitle_timestamp_invalid", codes)
        self.assertIn("subtitle_text_empty", codes)

    def test_end_must_follow_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "captions.srt"
            path.write_text("1\n00:00:02,000 --> 00:00:01,000\nText\n", encoding="utf-8")
            report = inspect_srt(path)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["issues"][0]["code"], "subtitle_end_not_after_start")

    def test_missing_subtitle_file_fails(self):
        report = inspect_srt("/not/a/real/file.srt")
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["issues"][0]["code"], "subtitle_file_missing")


    def test_empty_timestamp_endpoint_is_reported_not_crashed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "captions.srt"
            path.write_text("1\n --> 00:00:02,000\nText\n", encoding="utf-8")
            report = inspect_srt(path)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["issues"][0]["code"], "subtitle_timestamp_invalid")

if __name__ == "__main__":
    unittest.main()
