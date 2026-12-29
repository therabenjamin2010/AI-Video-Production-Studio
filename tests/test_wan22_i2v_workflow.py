import json
import unittest
from pathlib import Path

from generation.video import VideoGenerationRequest, build_bound_workflow

TEMPLATE_PATH = Path("workflows/wan2.2_ti2v_5b_i2v_api.json")
TEMPLATE = json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))


class Wan22ImageToVideoTests(unittest.TestCase):
    def request(self, filename="reference.png"):
        return VideoGenerationRequest(
            job_id="wan22-i2v-test", project_id="test-project", scene_id="scene-1",
            shot_id="shot-1", prompt="A person slowly turns toward the camera.",
            negative_prompt="flicker, distortion", duration_seconds=1.0,
            width=832, height=480, fps=16, seed=1234,
            reference_image_filename=filename, quality_mode="balanced",
        )

    def test_reference_image_is_bound_to_load_image_node(self):
        workflow = build_bound_workflow(TEMPLATE, self.request("uploads/portrait.png"))
        self.assertEqual(workflow["12"]["inputs"]["image"], "uploads/portrait.png")
        self.assertEqual(workflow["7"]["inputs"]["start_image"], ["12", 0])

    def test_i2v_template_has_explicit_task_and_binding(self):
        self.assertEqual(TEMPLATE["task"], "image-to-video")
        self.assertEqual(TEMPLATE["bindings"]["reference_image_filename"], "12.inputs.image")
        self.assertEqual(TEMPLATE["reference_conditioning"]["max_reference_images"], 1)
        self.assertFalse(TEMPLATE["reference_conditioning"]["multi_reference_supported"])

    def test_request_rejects_reference_paths_in_filename_field(self):
        with self.assertRaisesRegex(ValueError, "safe path inside"):
            self.request("../portrait.png").validate()

    def test_image_path_requires_supported_file_and_size(self):
        request = self.request()
        request = VideoGenerationRequest(**{**request.__dict__, "reference_image_path": "/not/a/real/image.png"})
        with self.assertRaisesRegex(ValueError, "existing local image file"):
            request.validate()


if __name__ == "__main__":
    unittest.main()
