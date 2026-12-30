import unittest

from production.resource_planner import build_resource_plan


class ResourcePlannerTests(unittest.TestCase):
    def setUp(self):
        self.shots = {"shots": [
            {"shot_id": "shot-001", "duration_seconds": 2.0},
            {"shot_id": "shot-002", "duration_seconds": 1.5},
        ]}

    def test_vace_depth_plan_orders_blender_depth_and_video(self):
        plan = build_resource_plan(
            self.shots, backend="comfyui-workflow", width=640, height=360,
            fps=24, control_video_mode="depth",
            include_blender_reference_stills=True,
        )
        tasks = {task["task_id"]: task for task in plan["tasks"]}
        self.assertEqual(tasks["control:shot-001"]["depends_on"], ["reference:shot-001"])
        self.assertEqual(tasks["depth:shot-001"]["depends_on"], ["control:shot-001"])
        self.assertEqual(tasks["video:shot-001"]["depends_on"], ["depth:shot-001"])
        self.assertEqual(tasks["encode:shot-001"]["depends_on"], ["video:shot-001"])
        self.assertEqual(plan["workload_totals"]["control_video_frames"], 84)
        self.assertEqual(plan["resource_lanes"]["gpu_inference"]["max_concurrency"], 1)
        self.assertFalse(plan["execution_started"])

    def test_plain_video_plan_does_not_add_depth_or_control_stages(self):
        plan = build_resource_plan(self.shots, backend="svd-xt-diffusers")
        stages = {task["stage"] for task in plan["tasks"]}
        self.assertNotIn("blender_reference_still", stages)
        self.assertNotIn("depth_estimation", stages)
        self.assertNotIn("blender_control_preview", stages)
        self.assertIn("video_generation", stages)

    def test_mock_plan_does_not_claim_video_generation(self):
        plan = build_resource_plan(self.shots, backend="mock")
        self.assertNotIn("video_generation", {task["stage"] for task in plan["tasks"]})
        self.assertEqual(plan["shot_count"], 2)

    def test_invalid_duplicate_shots_and_dimensions_are_rejected(self):
        duplicate = {"shots": [
            {"shot_id": "same"}, {"shot_id": "same"},
        ]}
        with self.assertRaisesRegex(ValueError, "duplicate shot_id"):
            build_resource_plan(duplicate)
        with self.assertRaisesRegex(ValueError, "width"):
            build_resource_plan(self.shots, width=0)

    def test_control_video_requires_explicit_blender_stage_opt_in(self):
        with self.assertRaisesRegex(ValueError, "requires include_blender_reference_stills"):
            build_resource_plan(self.shots, control_video_mode="depth")

    def test_non_depth_control_mode_skips_depth_estimation(self):
        plan = build_resource_plan(
            self.shots, control_video_mode="rgb", include_blender_reference_stills=True
        )
        self.assertNotIn("depth_estimation", {task["stage"] for task in plan["tasks"]})
        self.assertEqual(
            next(task for task in plan["tasks"] if task["task_id"] == "video:shot-001")["depends_on"],
            ["control:shot-001"],
        )


if __name__ == "__main__":
    unittest.main()
