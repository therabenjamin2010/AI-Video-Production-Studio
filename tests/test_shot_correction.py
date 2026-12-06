import unittest
from quality.shot_correction import build_shot_correction_plan


class ShotCorrectionTests(unittest.TestCase):
    def setUp(self):
        self.review = {"project_id": "p", "regeneration_queue": [{
            "asset_id": "asset-1", "status": "queued_for_human_approval",
            "reason_codes": ["expected_entity_not_detected"],
            "regeneration_request": {"shot_id": "shot-1", "prompt": "cinematic hero",
                "negative_prompt": "blurry", "width": 1024, "height": 576,
                "seed": 42, "reference_asset_ids": ["hero-ref"],
                "reference_strength": .7, "lora_name": "hero-style"}
        }]}

    def test_drafts_targeted_missing_entity_action_and_preserves_settings(self):
        seq = {"shots": [{"shot_id": "shot-1", "status": "review",
            "missing_entity_ids": ["hero"], "reason_codes": ["expected_entity_not_detected"]}]}
        plan = build_shot_correction_plan(self.review, seq)
        item = plan["corrections"][0]
        self.assertEqual(item["corrections"][0]["target_entity_ids"], ["hero"])
        self.assertEqual(item["preserved_generation_settings"]["seed"], 42)
        self.assertEqual(item["preserved_generation_settings"]["reference_asset_ids"], ["hero-ref"])
        self.assertEqual(item["original_prompt"], "cinematic hero")
        self.assertFalse(item["human_edit"]["approved"])
        self.assertEqual(item["execution_status"], "draft_only_not_executable")

    def test_region_mismatch_targets_only_flagged_region(self):
        seq = {"shots": [{"shot_id": "shot-1", "reason_codes": ["region_appearance_requires_review"],
            "region_checks": [{"entity_id": "hero", "region_type": "wardrobe", "status": "review"}]}]}
        plan = build_shot_correction_plan(self.review, seq)
        correction = next(x for x in plan["corrections"][0]["corrections"]
                          if x["issue"] == "region_appearance_requires_review")
        self.assertEqual(correction["region_checks"][0]["region_type"], "wardrobe")
        self.assertIn("correct only the mismatching region", correction["suggested_action"])

    def test_visual_diagnostics_create_specific_correction_evidence(self):
        plan = build_shot_correction_plan(
            self.review,
            temporal_report={"results": [{"asset_id": "asset-1", "status": "review",
                "issues": [{"code": "abrupt_visual_change_suspected",
                            "timestamp_seconds": 2.5, "measurement": 0.61}]}]},
            face_report={"results": [{"asset_id": "asset-1", "status": "review",
                "faces": [{"status": "review", "similarity": 0.41}]}]},
            region_report={"results": [{"asset_id": "asset-1", "entity_id": "hero",
                "region_type": "wardrobe", "status": "review",
                "reason": "region_appearance_mismatch", "similarity": 0.32}]},
            video_report={"assets": [{"asset_id": "asset-1", "status": "review",
                "issues": [{"code": "resolution_below_minimum", "severity": "warning"}]}]})
        item = plan["corrections"][0]
        issues = {x["issue"]: x for x in item["corrections"]}
        self.assertIn("abrupt_visual_change_suspected", issues)
        self.assertEqual(issues["abrupt_visual_change_suspected"]["evidence"][0]["timestamp_seconds"], 2.5)
        self.assertIn("face_appearance_mismatch", issues)
        self.assertIn("region_appearance_requires_review", issues)
        self.assertIn("technical_video_issue", issues)
        self.assertEqual(item["diagnostic_evidence_count"], 4)
        self.assertFalse(plan["automatic_prompt_rewrite_performed"])

    def test_semantic_and_image_integrity_findings_have_distinct_actions(self):
        plan = build_shot_correction_plan(self.review,
            visual_consistency_report={"assets": [{"asset_id": "asset-1",
                "decision": "review", "reason_codes": ["semantic_review"],
                "checks": {"semantic": {"status": "review"},
                           "technical": {"status": "failed"}}}]})
        issues = {x["issue"]: x for x in plan["corrections"][0]["corrections"]}
        self.assertIn("semantic_visual_review", issues)
        self.assertIn("technical_image_issue", issues)
        self.assertIn("broad visual signal", issues["semantic_visual_review"]["suggested_action"])
        self.assertIn("file integrity", issues["technical_image_issue"]["suggested_action"])

    def test_visual_evidence_without_mismatch_does_not_claim_face_failure(self):
        plan = build_shot_correction_plan(self.review,
            face_report={"results": [{"asset_id": "asset-1", "status": "review",
                "reason": "no_confident_face_detected", "faces": []}]})
        issues = {x["issue"] for x in plan["corrections"][0]["corrections"]}
        self.assertIn("face_appearance_requires_review", issues)
        self.assertNotIn("face_appearance_mismatch", issues)

    def test_missing_frames_does_not_claim_regeneration_is_needed(self):
        review = {"regeneration_queue": [{"asset_id": "a", "reason_codes": ["no_frames_supplied"],
            "regeneration_request": {"shot_id": "s", "prompt": "p"}}]}
        plan = build_shot_correction_plan(review)
        self.assertIn("do not regenerate solely", plan["corrections"][0]["corrections"][0]["suggested_action"])

    def test_missing_original_request_is_not_given_a_plan(self):
        plan = build_shot_correction_plan({"regeneration_queue": [
            {"asset_id": "a", "regeneration_request": None}]})
        self.assertEqual(plan["corrections"], [])

    def test_duplicate_sequence_rows_rejected(self):
        seq = {"shots": [{"shot_id": "shot-1"}, {"shot_id": "shot-1"}]}
        with self.assertRaisesRegex(ValueError, "duplicate"):
            build_shot_correction_plan(self.review, seq)

    def test_no_automatic_prompt_rewrite_or_generation(self):
        plan = build_shot_correction_plan(self.review)
        self.assertFalse(plan["automatic_prompt_rewrite_performed"])
        self.assertFalse(plan["automatic_generation_performed"])


if __name__ == "__main__":
    unittest.main()
