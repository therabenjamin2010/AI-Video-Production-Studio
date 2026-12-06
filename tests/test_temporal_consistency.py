import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from quality.temporal_consistency import analyze_frame_sequence, analyze_manifest


class FakeMotion:
    name = "fake"
    def __init__(self, values):
        self.values = iter(values)
    def compare(self, previous, current):
        return {"mean_frame_difference": next(self.values),
                "mean_optical_flow_magnitude": 0.1}


class TemporalConsistencyTests(unittest.TestCase):
    def frames(self, count):
        return [{"timestamp_seconds": float(i), "path": f"frame-{i}.jpg"} for i in range(count)]

    def test_abrupt_change_is_flagged(self):
        report = analyze_frame_sequence(self.frames(3), FakeMotion([0.1, 0.8]))
        self.assertEqual(report["status"], "review")
        self.assertEqual(report["issues"][0]["code"], "abrupt_visual_change_suspected")
        self.assertEqual(report["issues"][0]["timestamp_seconds"], 2.0)

    def test_low_change_window_is_flagged(self):
        report = analyze_frame_sequence(self.frames(5), FakeMotion([0.001, 0.002, 0.001, 0.2]),
                                        freeze_window=3)
        self.assertTrue(any(x["code"] == "low_visual_change_stretch" for x in report["issues"]))

    def test_normal_motion_passes(self):
        report = analyze_frame_sequence(self.frames(4), FakeMotion([0.05, 0.1, 0.2]))
        self.assertEqual(report["status"], "pass")

    def test_one_frame_not_compared(self):
        report = analyze_frame_sequence(self.frames(1), FakeMotion([]))
        self.assertEqual(report["status"], "not_compared")

    def test_invalid_threshold_rejected(self):
        with self.assertRaises(ValueError):
            analyze_frame_sequence(self.frames(2), FakeMotion([0.1]), cut_threshold=2)

    @patch("quality.temporal_consistency.analyze_video_clip")
    def test_manifest_missing_file_not_compared(self, analyze):
        with tempfile.TemporaryDirectory() as tmp:
            report = analyze_manifest({"clips": [{"asset_id": "missing", "video_path": "no.mp4"}]},
                                      FakeMotion([]), tmp)
        self.assertEqual(report["results"][0]["status"], "not_compared")
        analyze.assert_not_called()


if __name__ == "__main__":
    unittest.main()
