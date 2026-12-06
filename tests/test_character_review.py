import unittest
from quality.character_review import build_character_review_package


class CharacterReviewPackageTests(unittest.TestCase):
    def setUp(self):
        self.plan = {"shots": [
            {"shot_id": "shot-1", "sequence": 1,
             "expected_entities": [{"entity_id": "hero"}]},
            {"shot_id": "shot-2", "sequence": 2,
             "expected_entities": [{"entity_id": "hero"}]}
        ]}

    def test_combines_all_reports_by_shot(self):
        result = build_character_review_package(
            self.plan,
            appearance_report={"results": [{"detection_id": "det-1",
                "candidate_strength": "clear_candidate",
                "ranked_candidates": [{"entity_id": "hero", "similarity": .9}]}]},
            tracking_report={"results": [{"asset_id": "clip-1", "status": "pass",
                "tracks": [{"track_id": "track-1"}], "issues": []}]},
            film_continuity_report={"results": [
                {"shot_id": "shot-1", "status": "pass"},
                {"shot_id": "shot-2", "status": "pass"}]},
            detection_to_shot={"det-1": "shot-1"}, clip_to_shot={"clip-1": "shot-1"})
        self.assertEqual(result["summary"]["shot_count"], 2)
        self.assertEqual(result["shots"][0]["appearance_candidates"][0]["detection_id"], "det-1")
        self.assertEqual(result["shots"][0]["tracking"][0]["clip_id"], "clip-1")
        self.assertEqual(result["shots"][0]["review_decision"], "review")
        self.assertEqual(result["shots"][1]["review_decision"], "pass")
        self.assertIsNone(result["shots"][0]["appearance_candidates"][0]["approved_entity_id"])

    def test_missing_continuity_result_requires_review(self):
        result = build_character_review_package(self.plan)
        self.assertEqual(result["summary"]["review_count"], 2)
        self.assertIn("film_continuity_result_missing", result["shots"][0]["reason_codes"])

    def test_nonpassing_tracking_requires_review(self):
        result = build_character_review_package(self.plan,
            tracking_report={"results": [{"asset_id": "shot-1", "status": "review", "issues": [{"code": "x"}]}]})
        self.assertIn("character_tracking_requires_review", result["shots"][0]["reason_codes"])

    def test_unknown_detection_mapping_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown shot"):
            build_character_review_package(self.plan,
                appearance_report={"results": [{"detection_id": "det-1"}]},
                detection_to_shot={"det-1": "shot-x"})

    def test_unknown_clip_mapping_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown shot"):
            build_character_review_package(self.plan,
                tracking_report={"results": [{"asset_id": "clip-1", "status": "pass"}]},
                clip_to_shot={"clip-1": "shot-x"})

    def test_duplicate_continuity_rows_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            build_character_review_package(self.plan, film_continuity_report={"results": [
                {"shot_id": "shot-1", "status": "pass"},
                {"shot_id": "shot-1", "status": "pass"}]})

    def test_sequence_continuity_failure_gates_shot(self):
        result = build_character_review_package(self.plan,
            film_continuity_report={"results": [
                {"shot_id": "shot-1", "status": "pass"},
                {"shot_id": "shot-2", "status": "pass"}]},
            sequence_continuity_report={"shots": [
                {"shot_id": "shot-1", "status": "review",
                 "reason_codes": ["expected_entity_not_detected"]},
                {"shot_id": "shot-2", "status": "pass", "reason_codes": []}
            ]})
        self.assertEqual(result["shots"][0]["review_decision"], "review")
        self.assertIn("expected_entity_not_detected", result["shots"][0]["reason_codes"])
        self.assertEqual(result["shots"][1]["review_decision"], "pass")

    def test_appearance_never_passes_by_itself(self):
        result = build_character_review_package(self.plan,
            appearance_report={"results": [{"detection_id": "det-1"}]},
            detection_to_shot={"det-1": "shot-1"})
        self.assertEqual(result["shots"][0]["review_decision"], "review")
        self.assertEqual(result["shots"][0]["human_decision"]["status"], "pending")


