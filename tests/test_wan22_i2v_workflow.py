import json
import unittest
from pathlib import Path

from generation.video import VideoGenerationRequest, build_bound_workflow
from generation.video_runner import _assert_maximum_quality_readiness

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

    def test_character_reference_is_not_overridden_by_shared_fallback_path(self):
        from generation.video_runner import build_video_requests
        shots = {"shots": [{
            "shot_id": "shot-character", "project_id": "p1", "scene_id": "s1",
            "visual_action": "The character walks forward.",
            "continuity": {"character_ids": ["hero"], "location_id": "room"},
            "generation": {"reference_image_path": "build/keyframes/shot.png"}
        }]}
        request = build_video_requests(
            shots, reference_map={"hero": "hero-master.png", "room": "room-master.png"},
            reference_image_path="build/fallback.png"
        )[0]
        self.assertEqual(request.reference_image_filename, "hero-master.png")
        self.assertIsNone(request.reference_image_path)
        self.assertEqual(request.reference_image_source, "character_master")

    def test_shot_keyframe_filename_keeps_priority_over_master_and_fallback(self):
        from generation.video_runner import build_video_requests
        shots = {"shots": [{
            "shot_id": "shot-keyframe", "project_id": "p1", "scene_id": "s1",
            "visual_action": "A character turns.",
            "continuity": {"character_ids": ["hero"], "location_id": "room"},
            "generation": {}
        }]}
        request = build_video_requests(
            shots, reference_map={"hero": "hero-master.png", "room": "room-master.png"},
            shot_reference_map={"shot-keyframe": "approved-keyframe.png"},
            reference_image_path="build/fallback.png"
        )[0]
        self.assertEqual(request.reference_image_filename, "approved-keyframe.png")
        self.assertIsNone(request.reference_image_path)
        self.assertEqual(request.reference_image_source, "shot_keyframe")

    def test_shot_reference_asset_id_resolves_through_reference_map(self):
        from generation.video_runner import build_video_requests
        shots = {"shots": [{
            "shot_id": "shot-asset", "project_id": "p1", "scene_id": "s1",
            "visual_action": "A character enters.",
            "generation": {"reference_asset_ids": ["asset-hero"]}
        }]}
        request = build_video_requests(shots, reference_map={"asset-hero": "assets/hero.png"})[0]
        self.assertEqual(request.reference_image_filename, "assets/hero.png")
        self.assertEqual(request.reference_image_source, "shot_asset_id")

    def test_generation_manifest_exposes_per_shot_reference_audit(self):
        from generation.video_runner import run_video_generation
        from generation.video import MockVideoAdapter
        shots = {"shots": [{
            "shot_id": "shot-audit", "project_id": "p1", "scene_id": "s1",
            "visual_action": "A character enters.",
            "continuity": {"character_ids": ["hero"]},
            "generation": {"reference_asset_ids": ["asset-hero"]}
        }]}
        manifest = run_video_generation(
            shots, MockVideoAdapter(),
            reference_map={"hero": "hero-master.png"}
        )
        audit = manifest["reference_audit"][0]
        self.assertEqual(audit["source"], "character_master")
        self.assertEqual(audit["filename"], "hero-master.png")
        self.assertEqual(audit["reference_asset_ids"], ["asset-hero"])
        self.assertEqual(audit["asset_id_resolution"], "declared_but_not_selected")
        self.assertEqual(manifest["reference_audit_summary"]["conditioning_images_per_shot"], 1)

    def test_reference_image_is_bound_to_load_image_node(self):
        workflow = build_bound_workflow(TEMPLATE, self.request("uploads/portrait.png"))
        self.assertEqual(workflow["12"]["inputs"]["image"], "uploads/portrait.png")
        self.assertEqual(workflow["7"]["inputs"]["start_image"], ["12", 0])

    def test_i2v_reference_must_reach_latent_start_image(self):
        broken = json.loads(json.dumps(TEMPLATE))
        broken["workflow"]["7"]["inputs"]["start_image"] = ["3", 0]
        with self.assertRaisesRegex(ValueError, "not connected"):
            build_bound_workflow(broken, self.request())

    def test_i2v_reference_binding_must_target_load_image(self):
        broken = json.loads(json.dumps(TEMPLATE))
        broken["bindings"]["reference_image_filename"] = "5.inputs.text"
        with self.assertRaisesRegex(ValueError, "LoadImage.inputs.image"):
            build_bound_workflow(broken, self.request())

    def test_maximum_profile_is_applied_to_real_workflow_inputs(self):
        request = VideoGenerationRequest(
            job_id="wan22-max-test", project_id="test-project", scene_id="scene-1",
            shot_id="shot-1", prompt="A cinematic moving subject.", duration_seconds=1.0,
            width=832, height=480, fps=16, reference_image_filename="reference.png",
            quality_mode="maximum",
        )
        workflow = build_bound_workflow(TEMPLATE, request)
        self.assertEqual(workflow["8"]["inputs"]["steps"], 20)
        self.assertEqual(workflow["10"]["inputs"]["fps"], 24)
        self.assertEqual(workflow["7"]["inputs"]["length"], 25)
        width, height = workflow["7"]["inputs"]["width"], workflow["7"]["inputs"]["height"]
        self.assertLessEqual(width, 1280)
        self.assertLessEqual(height, 704)
        self.assertAlmostEqual(width / height, 832 / 480, delta=0.01)

    def test_maximum_quality_rejects_duration_over_workflow_frame_limit(self):
        request = VideoGenerationRequest(
            job_id="wan22-too-long", project_id="test-project", scene_id="scene-1",
            shot_id="shot-1", prompt="A cinematic moving subject.", duration_seconds=2.0,
            width=832, height=480, fps=16, reference_image_filename="reference.png",
            quality_mode="maximum",
        )
        with self.assertRaisesRegex(ValueError, "exceeds this workflow profile limit"):
            build_bound_workflow(TEMPLATE, request)

    def test_quality_profile_preserves_portrait_aspect_ratio(self):
        request = VideoGenerationRequest(
            job_id="wan22-portrait-test", project_id="test-project", scene_id="scene-1",
            shot_id="shot-1", prompt="A cinematic moving subject.", duration_seconds=1.0,
            width=576, height=1024, fps=16, reference_image_filename="reference.png",
            quality_mode="maximum",
        )
        workflow = build_bound_workflow(TEMPLATE, request)
        width, height = workflow["7"]["inputs"]["width"], workflow["7"]["inputs"]["height"]
        self.assertLess(width, height)
        self.assertAlmostEqual(width / height, 576 / 1024, delta=0.01)

    def test_generic_workflow_uses_selected_sampling_effort(self):
        generic = json.loads(Path("workflows/wan2.1_t2v_1.3b_native_api.json").read_text(encoding="utf-8"))
        generic.pop("quality_profiles", None)
        request = VideoGenerationRequest(
            job_id="wan21-quality-test", project_id="test-project", scene_id="scene-1",
            shot_id="shot-1", prompt="A cinematic moving subject.", duration_seconds=1.0,
            width=832, height=480, fps=16, quality_mode="maximum",
        )
        maximum = build_bound_workflow(generic, request)
        self.assertEqual(maximum["3"]["inputs"]["steps"], 12)
        balanced = build_bound_workflow(generic, VideoGenerationRequest(
            **{**request.__dict__, "quality_mode": "balanced"}
        ))
        self.assertEqual(balanced["3"]["inputs"]["steps"], 6)

    def test_maximum_mode_fails_if_workflow_cannot_accept_quality_steps(self):
        generic = json.loads(Path("workflows/wan2.1_t2v_1.3b_native_api.json").read_text(encoding="utf-8"))
        generic.pop("quality_profiles", None)
        generic["bindings"].pop("steps")
        maximum_request = VideoGenerationRequest(
            job_id="no-steps-test", project_id="test-project", scene_id="scene-1",
            shot_id="shot-1", prompt="A cinematic moving subject.", quality_mode="maximum",
        )
        with self.assertRaisesRegex(ValueError, "no sampling-steps binding"):
            build_bound_workflow(generic, maximum_request)

    def test_i2v_template_has_explicit_task_and_binding(self):
        self.assertEqual(TEMPLATE["task"], "image-to-video")
        self.assertEqual(TEMPLATE["bindings"]["reference_image_filename"], "12.inputs.image")
        self.assertEqual(TEMPLATE["reference_conditioning"]["max_reference_images"], 1)
        self.assertFalse(TEMPLATE["reference_conditioning"]["multi_reference_supported"])

    def test_maximum_quality_requires_measured_gpu_and_model_readiness(self):
        readiness = {
            "status": "smoke_test_passed",
            "stages": {
                "workflow_validation": {"status": "passed"},
                "model_matching": {"status": "compatible"},
                "hardware_advice": {"status": "measured_gpu_heuristic"},
            },
        }
        _assert_maximum_quality_readiness(readiness)

    def test_maximum_quality_rejects_unknown_hardware_capacity(self):
        readiness = {
            "status": "review_required",
            "stages": {
                "workflow_validation": {"status": "passed"},
                "model_matching": {"status": "compatible"},
                "hardware_advice": {"status": "unknown"},
            },
            "next_actions": ["Inspect the GPU runtime."],
        }
        with self.assertRaisesRegex(RuntimeError, "blocked"):
            _assert_maximum_quality_readiness(readiness)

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
