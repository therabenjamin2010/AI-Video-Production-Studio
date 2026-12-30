import json
import unittest
from pathlib import Path

from generation.video import VideoGenerationRequest, build_bound_workflow

TEMPLATE = json.loads(Path("workflows/wan2.2_ti2v_5b_t2v_api.json").read_text(encoding="utf-8"))


class Wan22WorkflowTests(unittest.TestCase):
    def request(self, mode, width, height, fps, duration=1.0):
        return VideoGenerationRequest(
            job_id="wan22-test", project_id="test-project", scene_id="scene-1",
            shot_id="shot-1", prompt="A realistic test scene with natural movement.",
            negative_prompt="flicker, distortion", duration_seconds=duration,
            width=width, height=height, fps=fps, seed=1234, quality_mode=mode,
        )

    def test_balanced_profile_binds_prompt_resolution_fps_and_steps(self):
        workflow = build_bound_workflow(TEMPLATE, self.request("balanced", 832, 480, 16))
        self.assertEqual(workflow["5"]["inputs"]["text"], "A realistic test scene with natural movement.")
        self.assertEqual(workflow["7"]["inputs"]["width"], 832)
        self.assertEqual(workflow["7"]["inputs"]["height"], 480)
        self.assertEqual(workflow["7"]["inputs"]["length"], 17)
        self.assertEqual(workflow["8"]["inputs"]["steps"], 12)
        self.assertEqual(workflow["10"]["inputs"]["fps"], 16)

    def test_maximum_profile_binds_720p_class_and_more_steps(self):
        workflow = build_bound_workflow(TEMPLATE, self.request("maximum", 1280, 704, 24))
        self.assertEqual(workflow["7"]["inputs"]["width"], 1280)
        self.assertEqual(workflow["7"]["inputs"]["height"], 704)
        self.assertEqual(workflow["8"]["inputs"]["steps"], 20)
        self.assertEqual(workflow["10"]["inputs"]["fps"], 24)

    def test_maximum_profile_scales_oversized_manual_dimensions_to_supported_envelope(self):
        workflow = build_bound_workflow(TEMPLATE, self.request("maximum", 1920, 1080, 24))
        # Preserve the requested 16:9 composition while fitting the 1280x704
        # profile envelope and the workflow's 16-pixel dimension alignment.
        self.assertEqual(workflow["7"]["inputs"]["width"], 1248)
        self.assertEqual(workflow["7"]["inputs"]["height"], 704)

    def test_long_clip_is_rejected_by_profile_frame_cap(self):
        with self.assertRaisesRegex(ValueError, "exceeds this workflow profile limit"):
            build_bound_workflow(TEMPLATE, self.request("maximum", 1280, 704, 24, duration=2.0))


if __name__ == "__main__":
    unittest.main()
