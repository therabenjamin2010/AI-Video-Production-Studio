import json
import tempfile
import unittest
from pathlib import Path

from quality.shot_correction import approve_shot_correction, build_shot_correction_plan


class ShotCorrectionApprovalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "build").mkdir()
        request = {"job_id": "job-1", "project_id": "p", "asset_id": "asset-1",
            "subject_type": "shot", "subject_id": "shot-1", "shot_id": "shot-1",
            "prompt": "original hero prompt", "negative_prompt": "blur",
            "width": 1024, "height": 576, "seed": 7,
            "reference_asset_ids": ["hero-ref"], "reference_strength": 0.7,
            "lora_name": "hero.safetensors", "consistency_profile_id": "hero-lock"}
        self.request = request
        review = {"project_id": "p", "automatic_regeneration_performed": False,
            "regeneration_queue": [{"asset_id": "asset-1", "status": "queued_for_human_approval",
                "regeneration_request": request, "reason_codes": ["expected_entity_not_detected"]}]}
        plan = build_shot_correction_plan(review)
        (self.root / "build/visual_review_package.json").write_text(json.dumps(review))
        (self.root / "build/shot_correction_plan.json").write_text(json.dumps(plan))

    def tearDown(self):
        self.temp.cleanup()

    def approve(self):
        return approve_shot_correction(self.root, "asset-1", "Reviewer",
            "Revised hero prompt with the same approved identity and framing.", "Reviewed reference")

    def test_approval_preserves_full_original_request_and_locks_settings(self):
        result = self.approve()
        self.assertEqual(result["execution_status"], "approved_not_executed")
        doc = json.loads((self.root / "build/approved_shot_corrections.json").read_text())
        item = doc["approved_corrections"][0]
        self.assertEqual(item["original_request"], self.request)
        self.assertEqual(item["revised_prompt"], "Revised hero prompt with the same approved identity and framing.")
        self.assertIn("reference_asset_ids", item["locked_fields"])
        self.assertFalse(doc["automatic_generation_performed"])

    def test_requires_reviewer_and_revised_prompt(self):
        with self.assertRaisesRegex(ValueError, "reviewer and revised_prompt"):
            approve_shot_correction(self.root, "asset-1", "", "new prompt")
        with self.assertRaisesRegex(ValueError, "reviewer and revised_prompt"):
            approve_shot_correction(self.root, "asset-1", "Reviewer", " ")

    def test_rejects_duplicate_approval(self):
        self.approve()
        with self.assertRaisesRegex(ValueError, "already has an approved correction"):
            self.approve()

    def test_rejects_stale_draft(self):
        plan_path = self.root / "build/shot_correction_plan.json"
        plan = json.loads(plan_path.read_text())
        plan["corrections"][0]["original_prompt"] = "stale prompt"
        plan_path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, "no longer matches"):
            self.approve()


if __name__ == "__main__":
    unittest.main()
