import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from generation.svd_xt_readiness import CACHE_REPO, _inspect_cache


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


if __name__ == "__main__":
    unittest.main()
