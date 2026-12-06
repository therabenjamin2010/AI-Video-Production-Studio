import unittest
from quality.sequence_continuity import build_sequence_continuity


class SequenceContinuityTests(unittest.TestCase):
    def setUp(self):
        self.plan = {"shots": [
            {"shot_id": "s1", "expected_entities": [{"entity_id": "hero"}, {"entity_id": "key"}]},
            {"shot_id": "s2", "expected_entities": [{"entity_id": "hero"}]}
        ]}

    def test_passes_when_expected_entities_are_mapped(self):
        report = build_sequence_continuity(self.plan, [
            {"shot_id": "s1", "frames": [{"detections": [
                {"entity_id": "hero", "track_id": "t1"}, {"entity_id": "key", "track_id": "t2"}]}]},
            {"shot_id": "s2", "frames": [{"detections": [{"entity_id": "hero", "track_id": "t3"}]}]}
        ])
        self.assertEqual(report["summary"]["pass_count"], 2)
        self.assertEqual(report["transitions"][0]["shared_entity_ids"], ["hero"])

    def test_missing_expected_entity_requires_review(self):
        report = build_sequence_continuity(self.plan, [
            {"shot_id": "s1", "frames": [{"detections": [{"entity_id": "hero"}]}]}
        ])
        self.assertIn("expected_entity_not_detected", report["shots"][0]["reason_codes"])
        self.assertIn("no_frames_supplied", report["shots"][1]["reason_codes"])

    def test_unassigned_detection_requires_review(self):
        report = build_sequence_continuity(self.plan, [
            {"shot_id": "s1", "frames": [{"detections": [{"track_id": "t1"}]}]}
        ])
        self.assertIn("unassigned_detection_requires_human_mapping", report["shots"][0]["reason_codes"])

    def test_duplicate_entity_in_frame_requires_review(self):
        report = build_sequence_continuity(self.plan, [
            {"shot_id": "s1", "frames": [{"detections": [
                {"entity_id": "hero"}, {"entity_id": "hero"}]}]}
        ])
        self.assertIn("duplicate_entity_detection_in_frame", report["shots"][0]["reason_codes"])

    def test_region_report_joined_and_nonpass_gates(self):
        report = build_sequence_continuity(self.plan, [
            {"shot_id": "s1", "frames": [{"detections": [{"entity_id": "hero"}, {"entity_id": "key"}]}]}
        ], {"results": [{"shot_id": "s1", "entity_id": "hero",
            "region_type": "wardrobe", "status": "review", "reason": "mismatch"}]})
        self.assertIn("region_appearance_requires_review", report["shots"][0]["reason_codes"])
        self.assertEqual(report["shots"][0]["region_checks"][0]["region_type"], "wardrobe")

    def test_unknown_shot_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown shot"):
            build_sequence_continuity(self.plan, [{"shot_id": "unknown", "frames": []}])

    def test_no_identity_inference_claimed(self):
        report = build_sequence_continuity(self.plan, [])
        self.assertFalse(report["model_inference_performed"])


if __name__ == "__main__":
    unittest.main()
