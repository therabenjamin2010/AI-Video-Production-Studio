import unittest
from unittest.mock import patch

from generation.comfyui import ComfyUIImageAdapter, ComfyUIError, build_comfyui_workflow
from generation.image import ImageGenerationRequest


class ComfyUITests(unittest.TestCase):
    def setUp(self):
        self.request = ImageGenerationRequest(
            job_id="image-ref-character-mara", project_id="film-01",
            asset_id="ref-character-mara", subject_type="character",
            subject_id="mara", prompt="Character turnaround sheet",
            negative_prompt="identity drift", seed=123,
        )

    def test_builds_standard_comfyui_workflow(self):
        workflow = build_comfyui_workflow(self.request, "test-model.safetensors")
        self.assertEqual(workflow["1"]["inputs"]["ckpt_name"], "test-model.safetensors")
        self.assertEqual(workflow["2"]["inputs"]["text"], "Character turnaround sheet")
        self.assertEqual(workflow["5"]["inputs"]["seed"], 123)
        self.assertEqual(workflow["7"]["class_type"], "SaveImage")

    def test_requires_checkpoint(self):
        with self.assertRaises(ValueError):
            build_comfyui_workflow(self.request, "")

    def test_submits_and_returns_image_metadata(self):
        adapter = ComfyUIImageAdapter(checkpoint="test-model.safetensors", timeout=2, poll_interval=0.01)
        adapter._request = unittest.mock.Mock(side_effect=[
            {"prompt_id": "prompt-abc"},
            {"prompt-abc": {"outputs": {"7": {"images": [
                {"filename": "mara.png", "subfolder": "ai_video_studio", "type": "output"}
            ]}}}},
        ])
        result = adapter.generate(self.request)
        self.assertEqual(result.status, "succeeded")
        self.assertIn("/view?", result.output_uri)
        self.assertIn("mara.png", result.output_uri)
        self.assertEqual(adapter._request.call_count, 2)

    def test_rejects_submission_without_prompt_id(self):
        adapter = ComfyUIImageAdapter(checkpoint="test-model.safetensors")
        adapter._request = unittest.mock.Mock(return_value={"error": "missing checkpoint"})
        with self.assertRaises(ComfyUIError):
            adapter.generate(self.request)


if __name__ == "__main__":
    unittest.main()
