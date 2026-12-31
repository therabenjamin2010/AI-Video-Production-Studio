import unittest
import tempfile
from pathlib import Path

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

    def test_unused_control_profile_does_not_force_blender_for_direct_ai_shots(self):
        plan = build_resource_plan(self.shots, control_video_mode="depth")
        stages = {task["stage"] for task in plan["tasks"]}
        self.assertNotIn("blender_reference_still", stages)
        self.assertNotIn("blender_control_preview", stages)
        self.assertNotIn("depth_estimation", stages)

    def test_non_depth_control_mode_skips_depth_estimation(self):
        plan = build_resource_plan(
            self.shots, control_video_mode="rgb", include_blender_reference_stills=True
        )
        self.assertNotIn("depth_estimation", {task["stage"] for task in plan["tasks"]})
        self.assertEqual(
            next(task for task in plan["tasks"] if task["task_id"] == "video:shot-001")["depends_on"],
            ["control:shot-001"],
        )


    def test_default_route_is_direct_ai_and_adds_no_blender_tasks(self):
        plan = build_resource_plan(self.shots)
        self.assertEqual([item["route"] for item in plan["route_decisions"]], ["direct_ai", "direct_ai"])
        self.assertNotIn("blender_reference_still", {task["stage"] for task in plan["tasks"]})
        self.assertTrue(all(not item["blender_reference_required"] for item in plan["route_decisions"]))

    def test_explicit_3d_requirement_selects_blender_for_only_that_shot(self):
        shots = {"shots": [
            {"shot_id": "shot-001", "duration_seconds": 2,
             "production_requirements": {"requires_precise_3d_geometry": True}},
            {"shot_id": "shot-002", "duration_seconds": 1.5},
        ]}
        plan = build_resource_plan(shots)
        blender_tasks = [task["shot_id"] for task in plan["tasks"] if task["stage"] == "blender_final_shot_video"]
        self.assertEqual(blender_tasks, ["shot-001"])
        self.assertNotIn("video:shot-001", {task["task_id"] for task in plan["tasks"]})
        self.assertEqual([item["route"] for item in plan["route_decisions"]], ["blender_assisted", "direct_ai"])

    def test_hybrid_schedule_serializes_shared_accelerator_by_default(self):
        shots = {"shots": [
            {"shot_id": "blender-1", "duration_seconds": 6,
             "production_requirements": {"requires_precise_3d_geometry": True}},
            {"shot_id": "wan-1", "duration_seconds": 10},
            {"shot_id": "blender-2", "duration_seconds": 8,
             "production_requirements": {"requires_repeatable_camera": True}},
            {"shot_id": "wan-2", "duration_seconds": 6},
        ]}
        plan = build_resource_plan(shots)
        schedule = plan["execution_schedule"]
        self.assertTrue(schedule)
        task_batches = [batch["task_ids"] for batch in schedule]
        self.assertIn("blender:blender-1", [task for batch in task_batches for task in batch])
        self.assertIn("video:wan-1", [task for batch in task_batches for task in batch])
        self.assertFalse(any(
            any(task.startswith("blender:") for task in batch)
            and any(task.startswith("video:") for task in batch)
            for batch in task_batches
        ))
        self.assertFalse(plan["execution_started"])

    def test_hybrid_schedule_allows_parallel_lanes_only_with_device_isolation(self):
        shots = {"shots": [
            {"shot_id": "blender-1", "production_requirements": {"requires_precise_3d_geometry": True}},
            {"shot_id": "wan-1"},
        ]}
        plan = build_resource_plan(shots, parallel_device_isolation=True)
        first_batch = plan["execution_schedule"][0]["task_ids"]
        self.assertIn("blender:blender-1", first_batch)
        self.assertIn("video:wan-1", first_batch)
        self.assertTrue(plan["parallel_device_isolation"])

    def test_lightweight_3d_and_repeatable_camera_route_to_threejs(self):
        shots = {"shots": [
            {"shot_id": "motion", "production_requirements": {"requires_motion_graphics": True}},
            {"shot_id": "camera", "production_requirements": {"requires_repeatable_camera": True}},
            {"shot_id": "precise", "production_requirements": {"requires_precise_3d_geometry": True}},
        ]}
        plan = build_resource_plan(shots)
        routes = {item["shot_id"]: item["execution_engine"] for item in plan["route_decisions"]}
        self.assertEqual(routes, {"motion": "threejs", "camera": "threejs", "precise": "blender"})
        stages = {task["stage"] for task in plan["tasks"]}
        self.assertIn("threejs_final_shot_video", stages)
        self.assertIn("blender_final_shot_video", stages)

    def test_threejs_asset_preference_is_respected_only_for_registered_glb(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            asset = root / "assets" / "scene.glb"
            asset.parent.mkdir()
            asset.write_bytes(b"glTF" + (2).to_bytes(4, "little") + (12).to_bytes(4, "little"))
            registry = {"assets": [{"asset_type": "3d_scene", "asset_id": "scene",
                                    "project_id": "film-1", "uri": "assets/scene.glb",
                                    "status": "approved", "preferred_engine": "threejs"}]}
            shots = {"shots": [{"shot_id": "shot-001", "reusable_3d_asset_ids": ["scene"]}]}
            plan = build_resource_plan(shots, asset_registry_document=registry, project_root=tmp, project_id="film-1")
            self.assertEqual(plan["route_decisions"][0]["execution_engine"], "threejs")
            self.assertIn("threejs_final_shot_video", {task["stage"] for task in plan["tasks"]})

    def test_scene_scoped_threejs_asset_is_automatically_assigned_to_its_shot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            asset = root / "assets" / "scene.glb"
            asset.parent.mkdir()
            asset.write_bytes(b"glTF" + (2).to_bytes(4, "little") + (12).to_bytes(4, "little"))
            registry = {"assets": [{"asset_type": "3d_scene", "asset_id": "scene",
                                    "project_id": "film-1", "uri": "assets/scene.glb",
                                    "status": "approved", "preferred_engine": "threejs",
                                    "scene_id": "scene-001"}]}
            shots = {"shots": [{"shot_id": "shot-001", "scene_id": "scene-001"}]}
            plan = build_resource_plan(shots, asset_registry_document=registry,
                                       project_root=tmp, project_id="film-1")
            decision = plan["route_decisions"][0]
            self.assertEqual(decision["execution_engine"], "threejs")
            self.assertEqual(decision["reusable_3d_asset_ids"], ["scene"])

    def test_blender_only_physical_interaction_overrides_threejs_requirements(self):
        shots = {"shots": [{"shot_id": "shot-001", "production_requirements": {
            "requires_motion_graphics": True, "requires_physical_interaction": True}}]}
        plan = build_resource_plan(shots)
        self.assertEqual(plan["route_decisions"][0]["execution_engine"], "blender")

    def test_reusable_asset_must_be_registered_and_valid_glb(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            asset = root / "assets" / "hero.glb"
            asset.parent.mkdir()
            asset.write_bytes(b"glTF" + (2).to_bytes(4, "little") + (12).to_bytes(4, "little"))
            registry = {"assets": [{"asset_type": "3d_scene", "asset_id": "hero",
                                    "project_id": "film-1", "uri": "assets/hero.glb",
                                    "status": "approved"}]}
            shots = {"shots": [{"shot_id": "shot-001", "reusable_3d_asset_ids": ["hero"]}]}
            plan = build_resource_plan(shots, asset_registry_document=registry, project_root=tmp, project_id="film-1")
            self.assertEqual(plan["route_decisions"][0]["route"], "reusable_3d")
            self.assertIn("blender_final_shot_video", {task["stage"] for task in plan["tasks"]})

    def test_unregistered_reusable_asset_is_rejected(self):
        shots = {"shots": [{"shot_id": "shot-001", "reusable_3d_asset_ids": ["missing"]}]}
        with self.assertRaisesRegex(ValueError, "unavailable or unregistered 3D assets"):
            build_resource_plan(shots)

    def test_native_blender_final_shots_bypass_wan_and_vace_control_stages(self):
        shots = {"shots": [
            {"shot_id": "shot-001", "duration_seconds": 2,
             "production_requirements": {"requires_precise_3d_geometry": True}},
            {"shot_id": "shot-002", "duration_seconds": 1.5},
        ]}
        plan = build_resource_plan(shots, control_video_mode="depth")
        tasks = {task["task_id"]: task for task in plan["tasks"]}
        self.assertIn("blender:shot-001", tasks)
        self.assertNotIn("video:shot-001", tasks)
        self.assertIn("video:shot-002", tasks)
        self.assertNotIn("control:shot-001", tasks)
        self.assertNotIn("depth:shot-001", tasks)
        self.assertEqual(plan["workload_totals"]["control_video_frames"], 0)


    def test_reusable_asset_from_another_project_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            asset = root / "assets" / "hero.glb"
            asset.parent.mkdir()
            asset.write_bytes(b"glTF" + (2).to_bytes(4, "little") + (12).to_bytes(4, "little"))
            registry = {"assets": [{"asset_type": "3d_scene", "asset_id": "hero",
                                    "project_id": "other-project", "uri": "assets/hero.glb",
                                    "status": "approved"}]}
            shots = {"shots": [{"shot_id": "shot-001", "reusable_3d_asset_ids": ["hero"]}]}
            with self.assertRaisesRegex(ValueError, "belongs to a different project"):
                build_resource_plan(shots, asset_registry_document=registry, project_root=tmp, project_id="film-1")

if __name__ == "__main__":
    unittest.main()
