import tempfile
import unittest
from pathlib import Path

from generation.svd_xt_adapter import StableVideoDiffusionXTAdapter
from generation.video import VideoGenerationRequest


class StableVideoDiffusionXTAdapterTests(unittest.TestCase):
    def request(self, **kwargs):
        return VideoGenerationRequest(
            job_id="job-1", project_id="project-1", scene_id="scene-1",
            shot_id="shot-1", prompt="A squirrel on a branch.",
            reference_image_path=kwargs.pop("reference_image_path", None),
            quality_mode=kwargs.pop("quality_mode", "balanced"), **kwargs,
        )

    def test_refuses_model_download_mode(self):
        with self.assertRaisesRegex(ValueError, "local-cache-only"):
            StableVideoDiffusionXTAdapter(local_files_only=False)

    def test_requires_reference_image(self):
        adapter = StableVideoDiffusionXTAdapter()
        with self.assertRaisesRegex(ValueError, "requires reference_image_path"):
            adapter.generate(self.request())

    def test_maximum_quality_is_blocked_until_verified(self):
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "reference.png"
            image.write_bytes(b"placeholder")
            adapter = StableVideoDiffusionXTAdapter()
            with self.assertRaisesRegex(ValueError, "Maximum Quality is not enabled"):
                adapter.generate(self.request(reference_image_path=str(image), quality_mode="maximum"))

    def test_rejects_requests_outside_the_verified_profile(self):
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "reference.png"
            image.write_bytes(b"placeholder")
            adapter = StableVideoDiffusionXTAdapter()
            request = self.request(reference_image_path=str(image), width=832, height=480, fps=16,
                                   duration_seconds=2.0)
            with self.assertRaisesRegex(ValueError, "fixed profile"):
                adapter.generate(request)

    def test_balanced_profile_uses_the_verified_pilot_configuration(self):
        adapter = StableVideoDiffusionXTAdapter()
        self.assertEqual(adapter.MODEL_ID, "stabilityai/stable-video-diffusion-img2vid-xt-1-1")
        self.assertTrue(adapter.name == "svd-xt-diffusers")
        self.assertIsNone(adapter._pipeline)


if __name__ == "__main__":
    unittest.main()
