import json
import tempfile
import unittest
from pathlib import Path

from production.hybrid_executor import (
    _blender_manifest_entries, _overlay_storyboard_shots, execute_hybrid, partition_shots,
)
from production.resource_planner import build_resource_plan


class HybridExecutorTests(unittest.TestCase):
    def test_partitions_interleaved_scene_shots_by_engine(self):
        shots = {"shots": [
            {"shot_id": "b1", "scene_id": "s1", "duration_seconds": 6,
             "production_requirements": {"requires_precise_3d_geometry": True}},
            {"shot_id": "w1", "scene_id": "s1", "duration_seconds": 10},
            {"shot_id": "b2", "scene_id": "s1", "duration_seconds": 8,
             "production_requirements": {"requires_repeatable_camera": True}},
            {"shot_id": "w2", "scene_id": "s1", "duration_seconds": 6},
        ]}
        plan = build_resource_plan(shots)
        from production.hybrid_executor import partition_shots_by_engine
        blender, threejs, wan = partition_shots_by_engine(shots, plan)
        self.assertEqual([item["shot_id"] for item in blender], ["b1"])
        self.assertEqual([item["shot_id"] for item in threejs], ["b2"])
        self.assertEqual([item["shot_id"] for item in wan], ["w1", "w2"])
        engine_batches = [[task for task in item["task_ids"] if task.startswith(("blender:", "threejs:", "video:"))]
                          for item in plan["execution_schedule"]]
        engine_batches = [batch for batch in engine_batches if batch]
        self.assertEqual(engine_batches, [["blender:b1"], ["video:w1"], ["threejs:b2"], ["video:w2"]])

    def test_partition_rejects_plan_for_different_shot_set(self):
        with self.assertRaisesRegex(ValueError, "do not exactly match"):
            partition_shots({"shots": [{"shot_id": "a"}]}, {"route_decisions": []})

    def test_storyboard_overlay_preserves_scene_data_and_applies_timing_locks(self):
        scene_manifest = {
            "project_id": "p", "scenes": [{"scene_id": "s1"}],
            "assets": [{"asset_id": "hero", "uri": "assets/hero.glb", "status": "approved"}],
            "shots": [{"shot_id": "b1", "scene_id": "s1", "camera": {"lens_mm": 35}}],
        }
        storyboard = [{"shot_id": "b1", "scene_id": "s1", "duration_seconds": 6,
                       "production_requirements": {"requires_precise_3d_geometry": True},
                       "camera": {"movement": "dolly"}}]
        result = _overlay_storyboard_shots(scene_manifest, storyboard, width=1280, height=720, fps=24)
        shot = result["shots"][0]
        self.assertEqual(shot["camera"], {"lens_mm": 35, "movement": "dolly"})
        self.assertEqual(shot["duration_seconds"], 6)
        self.assertEqual(shot["width"], 1280)
        self.assertEqual(result["assets"], scene_manifest["assets"])

    def test_blender_outputs_become_assembly_compatible_manifest_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clip = root / "final.mp4"
            clip.write_bytes(bytes([0, 0, 0, 24]) + b"ftypisom" + bytes([0, 0]))
            report = {"project_id": "p", "results": [{
                "shot_id": "b1",
                "final_video": {"status": "rendered", "output": "final.mp4",
                                "duration_seconds": 6, "fps": 24, "width": 1280, "height": 720},
            }]}
            requests, results = _blender_manifest_entries(
                root, report, [{"shot_id": "b1", "scene_id": "s1", "project_id": "p", "duration_seconds": 6}]
            )
            self.assertEqual(requests[0]["job_id"], "video-b1")
            self.assertEqual(results[0]["status"], "succeeded")
            self.assertEqual(results[0]["output_uri"], str(clip))

    def test_blender_worker_prepares_only_selected_final_shots(self):
        from engines.blender_worker import prepare_blender_render
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets").mkdir()
            (root / "engines").mkdir()
            (root / "engines" / "blender_render_references.py").write_text("# test", encoding="utf-8")
            (root / "assets" / "hero.glb").write_bytes(
                b"glTF" + (2).to_bytes(4, "little") + (12).to_bytes(4, "little")
            )
            manifest = {
                "project_id": "p", "scenes": [{"scene_id": "s1"}],
                "shots": [{"shot_id": "b1", "scene_id": "s1"}],
                "assets": [{"asset_id": "hero", "uri": "assets/hero.glb", "status": "approved"}],
            }
            (root / "scene_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            plan = prepare_blender_render(root, {
                "project_id": "p", "manifest_file": "scene_manifest.json",
                "shot_ids": ["b1"], "render_final_video": True,
                "output_dir": "renders", "blender_executable": "blender",
            })
            self.assertEqual(plan["status"], "ready_for_approval")
            self.assertTrue(plan["final_video_enabled"])
            self.assertIn("--final-video", plan["command"])
            self.assertIn("--shot-ids", plan["command"])
            with self.assertRaisesRegex(ValueError, "requires explicit shot_ids"):
                prepare_blender_render(root, {
                    "project_id": "p", "manifest_file": "scene_manifest.json",
                    "render_final_video": True, "blender_executable": "blender",
                })

    def test_executor_refuses_to_run_a_wan_task_before_its_dependencies(self):
        shots = {"shots": [{"shot_id": "w1", "scene_id": "s1", "project_id": "p"}]}
        plan = {
            "route_decisions": [{"shot_id": "w1", "execution_engine": "wan"}],
            "parallel_device_isolation": False,
            "tasks": [{"task_id": "video:w1", "shot_id": "w1", "stage": "video_generation",
                       "depends_on": ["depth:w1"], "resource_lane": "gpu_inference"}],
            "execution_schedule": [{"batch": 1, "task_ids": ["video:w1"]}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "not dependency-ready"):
                execute_hybrid(
                    Path(tmp), shots, plan, project_id="p",
                    blender_manifest=Path("unused.json"), output_dir=Path(tmp) / "out",
                    backend="mock", workflow_template=None, server="http://127.0.0.1:8188",
                    width=1280, height=720, fps=24, quality_mode="balanced",
                )

    def test_threejs_final_shot_requires_human_approval_before_manifest_access(self):
        shots = {"shots": [{"shot_id": "motion", "scene_id": "s1",
                            "production_requirements": {"requires_motion_graphics": True}}]}
        plan = build_resource_plan(shots)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "requires approved=true"):
                execute_hybrid(
                    Path(tmp), shots, plan, project_id="p",
                    blender_manifest=Path("missing.json"), output_dir=Path(tmp) / "out",
                    backend="mock", workflow_template=None,
                    server="http://127.0.0.1:8188", width=1280, height=720, fps=24,
                    quality_mode="balanced",
                )

    def test_real_hybrid_execution_requires_human_approval(self):
        shots = {"shots": [{"shot_id": "b1", "scene_id": "s1",
                            "production_requirements": {"requires_precise_3d_geometry": True}}]}
        plan = build_resource_plan(shots)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "requires approved=true"):
                execute_hybrid(
                    Path(tmp), shots, plan, project_id="p",
                    blender_manifest=Path("missing.json"), output_dir=Path(tmp) / "out",
                    backend="comfyui-workflow", workflow_template=None,
                    server="http://127.0.0.1:8188", width=1280, height=720, fps=24,
                    quality_mode="balanced",
                )


if __name__ == "__main__":
    unittest.main()
