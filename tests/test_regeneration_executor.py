import json
import tempfile
import unittest
from pathlib import Path

from generation.image import ImageGenerationResult
from quality.regeneration_executor import execute_approved_regeneration


class FakeComfyAdapter:
    name = "comfyui"

    def __init__(self):
        self.request = None

    def generate(self, request):
        self.request = request
        return ImageGenerationResult(request.job_id, "comfyui", "succeeded",
            "http://127.0.0.1:8188/view?filename=retry.png", "local-checkpoint", "test result")


class FakeMockAdapter:
    name = "mock"


class FailingComfyAdapter:
    name = "comfyui"

    def generate(self, request):
        raise RuntimeError("GPU out of memory")


class RegenerationExecutorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "build").mkdir()
        doc = {"automatic_generation_performed": False, "approved_requests": [{
            "approval": {"asset_id": "keyframe-shot-01", "attempt_number": 1},
            "execution_status": "approved_not_executed",
            "original_request": {"job_id": "image-shot-01", "project_id": "film-01",
                "asset_id": "keyframe-shot-01", "subject_type": "shot",
                "subject_id": "shot-01", "prompt": "same shot", "negative_prompt": "blur",
                "width": 1080, "height": 1920, "seed": 123,
                "reference_asset_ids": ["hero-ref"], "reference_image_filename": "hero.png",
                "reference_strength": 0.7, "lora_name": "hero.safetensors",
                "lora_model_strength": 0.8, "lora_clip_strength": 0.9,
                "consistency_profile_id": "hero-lock"}}]}
        (self.root / "build/approved_regeneration_requests.json").write_text(json.dumps(doc))

    def tearDown(self):
        self.temp.cleanup()

    def localize(self, manifest, server, output_dir, **kwargs):
        output_dir.mkdir(parents=True, exist_ok=True)
        path = output_dir / "retry-shot.png"
        path.write_bytes(b"test image bytes")
        return {"transferred_count": 1, "assets": [{"local_path": str(path)}]}

    def test_executes_approved_request_with_original_settings(self):
        adapter = FakeComfyAdapter()
        result = execute_approved_regeneration(self.root, "keyframe-shot-01",
            "http://127.0.0.1:8188", "local-checkpoint", adapter=adapter, localizer=self.localize)
        self.assertEqual(adapter.request.width, 1080)
        self.assertEqual(adapter.request.height, 1920)
        self.assertEqual(adapter.request.seed, 123)
        self.assertEqual(adapter.request.reference_image_filename, "hero.png")
        self.assertEqual(adapter.request.reference_strength, 0.7)
        self.assertEqual(adapter.request.lora_name, "hero.safetensors")
        self.assertEqual(result["execution_status"], "executed")
        saved = json.loads((self.root / "build/approved_regeneration_requests.json").read_text())
        self.assertEqual(saved["approved_requests"][0]["execution_status"], "executed")
        manifest = json.loads((self.root / "build/regeneration_results.json").read_text())
        self.assertTrue(manifest["results"][0]["review_required"])

    def test_uses_only_approved_revised_prompt_and_preserves_original_settings(self):
        approval_path = self.root / "build/approved_regeneration_requests.json"
        doc = json.loads(approval_path.read_text())
        original = doc["approved_requests"][0]["original_request"]
        correction = {"automatic_generation_performed": False,
            "approved_corrections": [{
                "approval": {"asset_id": "keyframe-shot-01", "approved": True},
                "original_request": original,
                "revised_prompt": "human-approved revised hero prompt",
                "execution_status": "approved_not_executed"}]}
        correction_path = self.root / "build/approved_shot_corrections.json"
        correction_path.write_text(json.dumps(correction))
        adapter = FakeComfyAdapter()
        execute_approved_regeneration(self.root, "keyframe-shot-01",
            "http://127.0.0.1:8188", "local-checkpoint",
            adapter=adapter, localizer=self.localize)
        self.assertEqual(adapter.request.prompt, "human-approved revised hero prompt")
        self.assertEqual(adapter.request.negative_prompt, "blur")
        self.assertEqual(adapter.request.seed, 123)
        self.assertEqual(adapter.request.reference_asset_ids, ("hero-ref",))
        self.assertEqual(adapter.request.lora_name, "hero.safetensors")
        saved = json.loads(correction_path.read_text())
        self.assertEqual(saved["approved_corrections"][0]["execution_status"], "executed")
        with self.assertRaisesRegex(ValueError, "already been executed"):
            execute_approved_regeneration(self.root, "keyframe-shot-01",
                "http://127.0.0.1:8188", "local-checkpoint",
                adapter=FakeComfyAdapter(), localizer=self.localize)

    def test_rejects_mock_backend(self):
        with self.assertRaisesRegex(ValueError, "real ComfyUI"):
            execute_approved_regeneration(self.root, "keyframe-shot-01",
                "http://127.0.0.1:8188", "local-checkpoint", adapter=FakeMockAdapter())

    def test_rejects_unapproved_or_already_executed_request(self):
        path = self.root / "build/approved_regeneration_requests.json"
        doc = json.loads(path.read_text())
        doc["approved_requests"][0]["execution_status"] = "executed"
        path.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "already been executed"):
            execute_approved_regeneration(self.root, "keyframe-shot-01",
                "http://127.0.0.1:8188", "local-checkpoint", adapter=FakeComfyAdapter())

    def test_failed_attempt_is_recorded_and_cannot_be_replayed(self):
        with self.assertRaisesRegex(RuntimeError, "attempt failed and has been recorded"):
            execute_approved_regeneration(self.root, "keyframe-shot-01",
                "http://127.0.0.1:8188", "local-checkpoint", adapter=FailingComfyAdapter())
        saved = json.loads((self.root / "build/approved_regeneration_requests.json").read_text())
        self.assertEqual(saved["approved_requests"][0]["execution_status"], "attempt_failed")
        with self.assertRaisesRegex(ValueError, "already been executed"):
            execute_approved_regeneration(self.root, "keyframe-shot-01",
                "http://127.0.0.1:8188", "local-checkpoint", adapter=FakeComfyAdapter())

    def test_successful_generation_with_localization_failure_is_consumed(self):
        def broken_localizer(*args, **kwargs):
            raise RuntimeError("network interrupted during download")
        with self.assertRaisesRegex(RuntimeError, "generation succeeded"):
            execute_approved_regeneration(self.root, "keyframe-shot-01",
                "http://127.0.0.1:8188", "local-checkpoint",
                adapter=FakeComfyAdapter(), localizer=broken_localizer)
        saved = json.loads((self.root / "build/approved_regeneration_requests.json").read_text())
        self.assertEqual(saved["approved_requests"][0]["execution_status"],
                         "generated_localization_failed")
        results = json.loads((self.root / "build/regeneration_results.json").read_text())
        self.assertEqual(results["results"][0]["execution_status"],
                         "generated_localization_failed")
        self.assertIn("network interrupted", results["results"][0]["localization_error"])
        with self.assertRaisesRegex(ValueError, "already been executed"):
            execute_approved_regeneration(self.root, "keyframe-shot-01",
                "http://127.0.0.1:8188", "local-checkpoint", adapter=FakeComfyAdapter())

    def test_requires_server_and_checkpoint(self):
        with self.assertRaisesRegex(ValueError, "server and installed checkpoint"):
            execute_approved_regeneration(self.root, "keyframe-shot-01", "", "")


if __name__ == "__main__":
    unittest.main()
