import unittest
from quality.vision_continuity_bridge import build_film_continuity_input
from quality.film_continuity import audit_film_continuity


class VisionContinuityBridgeTests(unittest.TestCase):
    def setUp(self):
        self.plan = {"shots": [
            {"shot_id": "shot-1", "sequence": 1,
             "expected_entities": [{"entity_id": "hero", "wardrobe": "blue"}]},
            {"shot_id": "shot-2", "sequence": 2,
             "expected_entities": [{"entity_id": "hero", "wardrobe": "blue"}]}
        ]}
        self.review = {"reviewer": "director", "identity_mapping_source": "explicit_human_review",
            "results": [
                {"asset_id": "frame-a", "observed_entities": [
                    {"detection_id": "det-1", "entity_id": "hero", "class_name": "person", "confidence": .9},
                    {"detection_id": "det-2", "entity_id": None, "class_name": "person"}]},
                {"asset_id": "shot-2", "observed_entities": [
                    {"detection_id": "det-3", "entity_id": "hero", "class_name": "person"}]}
            ]}

    def test_maps_human_approved_entities_and_preserves_unassigned_count(self):
        result = build_film_continuity_input(self.plan, self.review, {"frame-a": "shot-1"})
        self.assertEqual(result["shots"][0]["observed_entities"][0]["entity_id"], "hero")
        self.assertEqual(result["shots"][0]["unassigned_detection_count"], 1)
        self.assertEqual(result["unassigned_detection_count"], 1)
        self.assertFalse(result["model_identity_recognition_performed"])

    def test_missing_keyframe_keeps_expected_shot_for_review(self):
        review = dict(self.review, results=self.review["results"][:1])
        result = build_film_continuity_input(self.plan, review, {"frame-a": "shot-1"})
        self.assertEqual(result["shots"][1]["observed_entities"], [])

    def test_unknown_shot_mapping_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown shot"):
            build_film_continuity_input(self.plan, self.review, {"frame-a": "missing"})

    def test_duplicate_assets_rejected(self):
        review = dict(self.review, results=[self.review["results"][0], self.review["results"][0]])
        with self.assertRaisesRegex(ValueError, "unique"):
            build_film_continuity_input(self.plan, review, {"frame-a": "shot-1"})

    def test_multiple_keyframes_merge_same_entity_without_duplicate_entity_ids(self):
        review = dict(self.review, results=[
            {"asset_id": "frame-a", "observed_entities": [
                {"detection_id": "det-1", "entity_id": "hero", "class_name": "person"}]},
            {"asset_id": "frame-b", "observed_entities": [
                {"detection_id": "det-2", "entity_id": "hero", "class_name": "person"}]}
        ])
        result = build_film_continuity_input(self.plan, review,
            {"frame-a": "shot-1", "frame-b": "shot-1"})
        observed = result["shots"][0]["observed_entities"]
        self.assertEqual(len(observed), 1)
        self.assertEqual(observed[0]["detection_ids"], ["det-1", "det-2"])
        self.assertEqual(result["shots"][0]["duplicate_entity_detection_count"], 0)

    def test_duplicate_identity_within_one_keyframe_is_flagged_for_review(self):
        review = dict(self.review, results=[{"asset_id": "frame-a", "observed_entities": [
            {"detection_id": "det-1", "entity_id": "hero"},
            {"detection_id": "det-2", "entity_id": "hero"}]}])
        result = build_film_continuity_input(self.plan, review, {"frame-a": "shot-1"})
        report = audit_film_continuity(result)
        self.assertEqual(len(result["shots"][0]["observed_entities"]), 1)
        self.assertIn("duplicate_entity_detections_requires_review",
                      [x["code"] for x in report["results"][0]["issues"]])

    def test_requires_human_reviewed_identity_report(self):
        review = dict(self.review, identity_mapping_source="model_guess")
        with self.assertRaisesRegex(ValueError, "explicit human review"):
            build_film_continuity_input(self.plan, review)

    def test_output_runs_through_film_audit_and_unassigned_detection_requires_review(self):
        result = build_film_continuity_input(self.plan, self.review, {"frame-a": "shot-1"})
        report = audit_film_continuity(result)
        self.assertEqual(report["summary"]["review_count"], 1)
        self.assertEqual(report["summary"]["pass_count"], 1)
        self.assertIn("unassigned_detection_requires_review",
                      [x["code"] for x in report["results"][0]["issues"]])


if __name__ == "__main__":
    unittest.main()
