import unittest
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch
from generation.comfyui import ComfyUIImageAdapter, ComfyUIError, build_comfyui_workflow
from generation.image import ImageGenerationRequest

class ComfyUITests(unittest.TestCase):
    def setUp(self):
        self.request = ImageGenerationRequest(job_id="image-ref-character-mara", project_id="film-01",
            asset_id="ref-character-mara", subject_type="character", subject_id="mara",
            prompt="Character turnaround sheet", negative_prompt="identity drift", seed=123)

    def test_builds_standard_comfyui_workflow(self):
        workflow = build_comfyui_workflow(self.request, "test-model.safetensors")
        self.assertEqual(workflow["1"]["inputs"]["ckpt_name"], "test-model.safetensors")
        self.assertEqual(workflow["2"]["inputs"]["text"], "Character turnaround sheet")
        self.assertEqual(workflow["5"]["inputs"]["seed"], 123)
        self.assertEqual(workflow["5"]["inputs"]["denoise"], 1.0)
        self.assertEqual(workflow["7"]["class_type"], "SaveImage")

    def test_reference_image_switches_to_img2img(self):
        request = ImageGenerationRequest(**{**self.request.to_dict(), "reference_image_filename": "mara-approved.png",
                                             "reference_strength": 0.55})
        workflow = build_comfyui_workflow(request, "test-model.safetensors")
        self.assertEqual(workflow["4"]["class_type"], "LoadImage")
        self.assertEqual(workflow["9"]["class_type"], "VAEEncode")
        self.assertEqual(workflow["5"]["inputs"]["latent_image"], ["9", 0])
        self.assertEqual(workflow["5"]["inputs"]["denoise"], 0.55)

    def test_lora_is_applied_before_text_encoding(self):
        request = ImageGenerationRequest(**{**self.request.to_dict(), "lora_name": "characters/mara.safetensors",
                                             "lora_model_strength": 0.8})
        workflow = build_comfyui_workflow(request, "test-model.safetensors")
        self.assertEqual(workflow["8"]["class_type"], "LoraLoader")
        self.assertEqual(workflow["5"]["inputs"]["model"], ["8", 0])
        self.assertEqual(workflow["2"]["inputs"]["clip"], ["8", 1])

    def test_rejects_unsafe_reference_filename(self):
        request = ImageGenerationRequest(**{**self.request.to_dict(), "reference_image_filename": "../private.png"})
        with self.assertRaises(ValueError):
            request.validate()

    def test_requires_checkpoint(self):
        with self.assertRaises(ValueError):
            build_comfyui_workflow(self.request, "")

    def test_submits_and_returns_image_metadata(self):
        adapter = ComfyUIImageAdapter(checkpoint="test-model.safetensors", timeout=2, poll_interval=0.01)
        adapter._request = Mock(side_effect=[{"prompt_id": "prompt-abc"},
            {"prompt-abc": {"outputs": {"7": {"images": [{"filename": "mara.png", "subfolder": "ai_video_studio",
                                                            "type": "output"}]}}}}])
        result = adapter.generate(self.request)
        self.assertEqual(result.status, "succeeded")
        self.assertIn("/view?", result.output_uri)
        self.assertIn("mara.png", result.output_uri)
        self.assertEqual(adapter._request.call_count, 2)


    def test_downloads_generated_image_when_output_dir_is_configured(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return b"fake-png-data"

        with tempfile.TemporaryDirectory() as folder:
            adapter = ComfyUIImageAdapter(checkpoint="test-model.safetensors", timeout=2,
                poll_interval=0.01, output_dir=folder)
            adapter._request = Mock(side_effect=[{"prompt_id": "prompt-abc"},
                {"prompt-abc": {"outputs": {"7": {"images": [{"filename": "mara.png",
                    "subfolder": "ai_video_studio", "type": "output"}]}}}}])
            with patch("generation.comfyui.urllib.request.urlopen", return_value=Response()) as download:
                result = adapter.generate(self.request)
            expected = Path(folder) / "ref-character-mara.png"
            self.assertEqual(Path(result.output_path), expected.resolve())
            self.assertEqual(expected.read_bytes(), b"fake-png-data")
            download.assert_called_once()

    def test_download_failure_is_reported_as_comfyui_error(self):
        import urllib.error
        with tempfile.TemporaryDirectory() as folder:
            adapter = ComfyUIImageAdapter(checkpoint="test-model.safetensors",
                timeout=2, poll_interval=0.01, output_dir=folder)
            adapter._request = Mock(side_effect=[{"prompt_id": "prompt-abc"},
                {"prompt-abc": {"outputs": {"7": {"images": [{"filename": "mara.png"}]}}}}])
            with patch("generation.comfyui.urllib.request.urlopen",
                       side_effect=urllib.error.URLError("offline")):
                with self.assertRaisesRegex(ComfyUIError, "Image download failed"):
                    adapter.generate(self.request)

    def test_rejects_submission_without_prompt_id(self):
        adapter = ComfyUIImageAdapter(checkpoint="test-model.safetensors")
        adapter._request = Mock(return_value={"error": "missing checkpoint"})
        with self.assertRaises(ComfyUIError):
            adapter.generate(self.request)

if __name__ == "__main__":
    unittest.main()
