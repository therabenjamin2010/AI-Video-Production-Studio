import unittest
from quality.character_tracking import associate_detections, intersection_over_union, analyze_manifest


class CharacterTrackingTests(unittest.TestCase):
    def test_iou_exact_overlap(self):
        self.assertAlmostEqual(intersection_over_union([0, 0, 10, 10], [0, 0, 10, 10]), 1.0)

    def test_same_subject_boxes_associate_across_frames(self):
        frames = [
            {"timestamp_seconds": 0, "detections": [{"bbox": [0, 0, 20, 20], "subject_id": "hero"}]},
            {"timestamp_seconds": 1, "detections": [{"bbox": [2, 0, 22, 20], "subject_id": "hero"}]},
        ]
        report = associate_detections(frames, iou_threshold=0.5)
        self.assertEqual(len(report["tracks"]), 1)
        self.assertEqual(len(report["tracks"][0]["observations"]), 2)
        self.assertEqual(report["observed_subjects"], ["hero"])

    def test_unlabelled_detections_get_track_ids_not_character_names(self):
        report = associate_detections([
            {"timestamp_seconds": 0, "detections": [{"bbox": [0, 0, 10, 10]}]}
        ])
        self.assertEqual(report["tracks"][0]["track_id"], "track-0001")
        self.assertIsNone(report["tracks"][0]["subject_id"])
        self.assertFalse(report["identity_recognition_performed"])

    def test_expected_missing_character_flagged(self):
        report = associate_detections([{"timestamp_seconds": 0, "detections": []}],
                                      expected_subjects=["hero"])
        self.assertEqual(report["issues"][0]["code"], "expected_subject_not_detected")
        self.assertEqual(report["status"], "review")

    def test_duplicate_subject_detections_flagged(self):
        report = associate_detections([{"timestamp_seconds": 0, "detections": [
            {"bbox": [0, 0, 10, 10], "subject_id": "hero"},
            {"bbox": [20, 0, 30, 10], "subject_id": "hero"}]}])
        self.assertTrue(any(x["code"] == "duplicate_subject_detections_in_frame"
                            for x in report["issues"]))

    def test_gap_can_be_configured(self):
        frames = [
            {"timestamp_seconds": 0, "detections": [{"bbox": [0, 0, 10, 10]}]},
            {"timestamp_seconds": 1, "detections": []},
            {"timestamp_seconds": 2, "detections": [{"bbox": [0, 0, 10, 10]}]},
        ]
        report = associate_detections(frames, max_gap_frames=1)
        self.assertEqual(len(report["tracks"]), 1)

    def test_conflicting_subject_label_on_same_box_flags_possible_switch(self):
        frames = [
            {"timestamp_seconds": 0, "detections": [{"bbox": [0, 0, 20, 20], "subject_id": "hero"}]},
            {"timestamp_seconds": 1, "detections": [{"bbox": [1, 0, 21, 20], "subject_id": "villain"}]},
        ]
        report = associate_detections(frames, iou_threshold=0.5)
        self.assertTrue(any(x["code"] == "possible_identity_label_switch"
                            for x in report["issues"]))

    def test_bad_box_rejected(self):
        with self.assertRaises(ValueError):
            associate_detections([{"timestamp_seconds": 0,
                                   "detections": [{"bbox": [1, 1, 1, 2]}]}])

    def test_manifest_output(self):
        report = analyze_manifest({"clips": [{"asset_id": "shot-1",
            "frames": [{"timestamp_seconds": 0, "detections": []}]}]})
        self.assertEqual(report["summary"]["clip_count"], 1)


if __name__ == "__main__":
    unittest.main()
