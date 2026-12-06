import unittest
from generation.image import ImageGenerationRequest
from generation.mock_image import MockImageAdapter
from generation.runner import build_image_requests, run_image_generation

class ImageGenerationTests(unittest.TestCase):
    def setUp(self):
        self.plan = {"project_id": "film-01", "assets": [{"asset_id": "ref-character-mara", "subject_type": "character", "subject_id": "mara", "prompt": "Character turnaround sheet", "negative_prompt": "identity drift"}]}
    def test_builds_stable_request(self):
        request = build_image_requests(self.plan)[0]
        self.assertEqual(request.job_id, "image-ref-character-mara")
        self.assertEqual(request.project_id, "film-01")
    def test_mock_does_not_claim_image_exists(self):
        manifest = run_image_generation(self.plan, MockImageAdapter())
        self.assertEqual(manifest["execution_mode"], "simulation")
        self.assertEqual(manifest["results"][0]["status"], "simulated")
        self.assertIsNone(manifest["results"][0]["output_uri"])
    def test_reference_and_consistency_settings_are_preserved(self):
        asset = self.plan["assets"][0]
        asset.update({"reference_image_filename": "mara-approved.png", "reference_strength": 0.4,
                      "lora_name": "mara.safetensors", "consistency_profile_id": "mara-v1",
                      "input_reference_asset_ids": ["ref-mara"]})
        manifest = run_image_generation(self.plan, MockImageAdapter())
        request = manifest["requests"][0]
        self.assertEqual(request["reference_image_filename"], "mara-approved.png")
        self.assertEqual(request["reference_strength"], 0.4)
        self.assertEqual(request["lora_name"], "mara.safetensors")
        self.assertEqual(request["consistency_profile_id"], "mara-v1")
        self.assertEqual(request["reference_asset_ids"], ["ref-mara"])

    def test_rejects_duplicate_asset_ids(self):
        self.plan["assets"].append(dict(self.plan["assets"][0]))
        with self.assertRaises(ValueError): build_image_requests(self.plan)
    def test_rejects_invalid_dimensions(self):
        request = ImageGenerationRequest("job-1", "film-01", "asset-1", "character", "mara", "prompt", width=32)
        with self.assertRaises(ValueError): request.validate()
    def test_rejects_missing_prompt(self):
        self.plan["assets"][0]["prompt"] = ""
        with self.assertRaises(ValueError): build_image_requests(self.plan)

if __name__ == "__main__": unittest.main()
