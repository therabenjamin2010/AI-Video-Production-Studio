import json
import tempfile
import unittest
from pathlib import Path

from quality.controlled_regeneration import prepare_regeneration


class ControlledRegenerationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.review = {"automatic_regeneration_performed": False,
            "regeneration_queue": [{"asset_id": "keyframe-shot-01",
                "status": "queued_for_human_approval", "attempts_used": 0,
                "attempts_remaining": 2, "regeneration_request": {
                    "asset_id": "keyframe-shot-01", "subject_type": "shot",
                    "prompt": "A cinematic close-up", "negative_prompt": "blur",
                    "width": 1080, "height": 1920, "seed": 42,
                    "reference_asset_ids": ["hero-ref"],
                    "reference_image_filename": "hero.png", "reference_strength": 0.7,
                    "lora_name": "hero.safetensors", "lora_model_strength": 0.8,
                    "lora_clip_strength": 0.9, "consistency_profile_id": "hero-lock"}}]}
        (self.root / "build").mkdir()
        (self.root / "build/visual_review_package.json").write_text(json.dumps(self.review))

    def tearDown(self):
        self.temp.cleanup()

    def test_approval_preserves_original_settings_and_does_not_execute(self):
        result = prepare_regeneration(self.root, "keyframe-shot-01", "Reviewer", "Face drift")
        data = json.loads((self.root / result["output_path"]).read_text())
        item = data["approved_requests"][0]
        self.assertEqual(item["original_request"]["prompt"], "A cinematic close-up")
        self.assertEqual(item["original_request"]["width"], 1080)
        self.assertEqual(item["original_request"]["reference_image_filename"], "hero.png")
        self.assertEqual(item["approval"]["attempt_number"], 1)
        self.assertEqual(item["execution_status"], "approved_not_executed")
        self.assertFalse(data["automatic_generation_performed"])

    def test_duplicate_pending_approval_is_rejected(self):
        prepare_regeneration(self.root, "keyframe-shot-01", "Reviewer", "Retry")
        with self.assertRaisesRegex(ValueError, "already has an approved"):
            prepare_regeneration(self.root, "keyframe-shot-01", "Reviewer", "Again")

    def test_retry_limit_is_enforced(self):
        self.review["regeneration_queue"][0]["status"] = "retry_limit_reached"
        (self.root / "build/visual_review_package.json").write_text(json.dumps(self.review))
        with self.assertRaisesRegex(ValueError, "not eligible"):
            prepare_regeneration(self.root, "keyframe-shot-01", "Reviewer", "Retry")

    def test_missing_original_request_is_rejected(self):
        self.review["regeneration_queue"][0]["regeneration_request"] = None
        (self.root / "build/visual_review_package.json").write_text(json.dumps(self.review))
        with self.assertRaisesRegex(ValueError, "missing"):
            prepare_regeneration(self.root, "keyframe-shot-01", "Reviewer", "Retry")


if __name__ == "__main__":
    unittest.main()
