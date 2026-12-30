import os
import sys
from types import SimpleNamespace
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from generation.svd_xt_readiness import CACHE_REPO, _inspect_cache, assess_svd_xt_readiness


class SvdXtReadinessTests(unittest.TestCase):
    def test_missing_cache_is_reported_without_download_attempt(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"HF_HUB_CACHE": directory}):
                result = _inspect_cache()
        self.assertFalse(result["complete"])
        self.assertIsNone(result["revision"])
        self.assertEqual(result["model_id"], "stabilityai/stable-video-diffusion-img2vid-xt-1-1")

    def test_complete_main_snapshot_is_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / CACHE_REPO
            revision = "a" * 40
            snapshot = repo / "snapshots" / revision
            (repo / "refs").mkdir(parents=True)
            (repo / "refs" / "main").write_text(revision, encoding="utf-8")
            for relative in (
                "model_index.json",
                "scheduler/scheduler_config.json",
                "feature_extractor/preprocessor_config.json",
                "image_encoder/config.json",
                "image_encoder/model.safetensors",
                "unet/config.json",
                "unet/diffusion_pytorch_model.fp16.safetensors",
                "vae/config.json",
                "vae/diffusion_pytorch_model.fp16.safetensors",
            ):
                path = snapshot / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("{}", encoding="utf-8")
            with patch.dict(os.environ, {"HF_HUB_CACHE": directory}):
                result = _inspect_cache()
        self.assertTrue(result["complete"])
        self.assertEqual(result["revision"], revision)
        self.assertTrue(all(result["checks"].values()))

    def test_missing_scheduler_config_marks_cached_model_incomplete(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / CACHE_REPO
            revision = "b" * 40
            snapshot = repo / "snapshots" / revision
            (repo / "refs").mkdir(parents=True)
            (repo / "refs" / "main").write_text(revision, encoding="utf-8")
            for relative in (
                "model_index.json",
                "feature_extractor/preprocessor_config.json",
                "image_encoder/config.json",
                "image_encoder/model.safetensors",
                "unet/config.json",
                "unet/diffusion_pytorch_model.fp16.safetensors",
                "vae/config.json",
                "vae/diffusion_pytorch_model.fp16.safetensors",
            ):
                path = snapshot / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("{}", encoding="utf-8")
            with patch.dict(os.environ, {"HF_HUB_CACHE": directory}):
                result = _inspect_cache()
        self.assertFalse(result["complete"])
        self.assertFalse(result["checks"]["scheduler_config"])

    def test_malformed_main_ref_is_rejected_before_snapshot_lookup(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / CACHE_REPO
            (repo / "refs").mkdir(parents=True)
            (repo / "refs" / "main").write_text("../../outside", encoding="utf-8")
            result = _inspect_cache()
        self.assertFalse(result["complete"])
        self.assertIsNone(result["revision"])
        self.assertIsNone(result["snapshot_path"])

    def test_invalid_utf8_main_ref_is_reported_without_crashing(self):
        with tempfile.TemporaryDirectory() as directory:
            refs = Path(directory) / CACHE_REPO / "refs"
            refs.mkdir(parents=True)
            (refs / "main").write_bytes(b"\\xff\\xfe")
            with patch.dict(os.environ, {"HF_HUB_CACHE": directory}):
                result = _inspect_cache()
        self.assertFalse(result["complete"])
        self.assertIsNone(result["revision"])
        self.assertIn("UnicodeDecodeError", result["revision_error"])

    def test_unreadable_main_ref_is_reported_without_crashing(self):
        with tempfile.TemporaryDirectory() as directory:
            refs = Path(directory) / CACHE_REPO / "refs"
            refs.mkdir(parents=True)
            (refs / "main").write_text("a" * 40, encoding="utf-8")
            original_read_text = Path.read_text

            def guarded_read_text(path, *args, **kwargs):
                if path.name == "main":
                    raise PermissionError("test unreadable cache ref")
                return original_read_text(path, *args, **kwargs)

            with (
                patch.dict(os.environ, {"HF_HUB_CACHE": directory}),
                patch.object(Path, "read_text", guarded_read_text),
            ):
                result = _inspect_cache()
                result = _inspect_cache()
        self.assertFalse(result["complete"])
        self.assertIsNone(result["revision"])
        self.assertIn("PermissionError", result["revision_error"])

    def test_missing_huggingface_hub_blocks_readiness(self):
        versions = {
            "torch": "2.9.0", "diffusers": "0.32.2", "transformers": "4.47.1",
            "accelerate": "1.2.1", "Pillow": "11.0.0", "huggingface-hub": None,
        }
        fake_torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False))
        with patch("generation.svd_xt_readiness._package_version",
                   side_effect=lambda name: versions[name]), \
             patch("generation.svd_xt_readiness._inspect_cache",
                   return_value={"complete": True, "checks": {}, "revision": "a" * 40}), \
             patch.dict(sys.modules, {"torch": fake_torch}):
            result = assess_svd_xt_readiness()
        self.assertFalse(result["dependencies_ready"])
        self.assertEqual(result["status"], "blocked")
        self.assertIn("One or more required Python packages are missing.", result["blockers"])

    def test_cuda_unavailable_blocks_readiness_even_with_dependencies_and_cache(self):
        versions = {
            "torch": "2.9.0", "diffusers": "0.32.2", "transformers": "4.47.1",
            "accelerate": "1.2.1", "Pillow": "11.0.0", "huggingface-hub": "0.27.0",
        }
        fake_torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False))
        with patch("generation.svd_xt_readiness._package_version",
                   side_effect=lambda name: versions[name]), \
             patch("generation.svd_xt_readiness._inspect_cache",
                   return_value={"complete": True, "checks": {}, "revision": "a" * 40}), \
             patch.dict(sys.modules, {"torch": fake_torch}):
            result = assess_svd_xt_readiness()
        self.assertTrue(result["dependencies_ready"])
        self.assertFalse(result["ready"])
        self.assertIn("No usable CUDA GPU is available in this runtime.", result["blockers"])


if __name__ == "__main__":
    unittest.main()
