import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.shot_repair_executor import execute_approved_repairs


class ShotRepairExecutorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.plan = {"project_id": "demo", "repair_plan_fingerprint": "fingerprint-123",
                     "shots": [{"shot_id": "shot-a", "scene_id": "scene-1",
                                "source_job_id": "video-shot-a", "engine": "wan",
                                "original_output_uri": "old/shot-a.mp4",
                                "attempt_number": 1, "max_attempts": 2,
                                "status": "awaiting_human_approval", "execution_authorized": False,
                                "blocked_reasons": [], "preserve_original": True,
                                "regenerate_neighbors": False}]}
        self.approval = {"approved": True, "repair_plan_fingerprint": "fingerprint-123",
                         "approved_shot_ids": ["shot-a"]}
        self.storyboard = {"shots": [
            {"shot_id": "shot-a", "scene_id": "scene-1", "duration_seconds": 4},
            {"shot_id": "shot-b", "scene_id": "scene-1", "duration_seconds": 4}]}
        self.resource = {"route_decisions": [
            {"shot_id": "shot-a", "execution_engine": "wan"},
            {"shot_id": "shot-b", "execution_engine": "wan"}],
            "tasks": [
                {"task_id": "video:shot-a", "shot_id": "shot-a", "stage": "video_generation", "depends_on": []},
                {"task_id": "encode:shot-a", "shot_id": "shot-a", "stage": "video_encode_and_qc",
                 "depends_on": ["video:shot-a"]},
                {"task_id": "video:shot-b", "shot_id": "shot-b", "stage": "video_generation", "depends_on": []}]}
        self.source = {"project_id": "demo", "requests": [
            {"job_id": "video-shot-a", "shot_id": "shot-a", "engine": "wan"},
            {"job_id": "video-shot-b", "shot_id": "shot-b", "engine": "wan"}],
            "results": [
                {"job_id": "video-shot-a", "status": "succeeded", "output_uri": "old/shot-a.mp4"},
                {"job_id": "video-shot-b", "status": "succeeded", "output_uri": "old/shot-b.mp4"}]}
        self.paths = {
            "plan_path": self.write("plan.json", self.plan),
            "approval_path": self.write("approval.json", self.approval),
            "storyboard_path": self.write("storyboard.json", self.storyboard),
            "resource_plan_path": self.write("resource.json", self.resource),
            "source_manifest_path": self.write("source.json", self.source),
        }

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def invoke(self, output="repair-output", manifest="versions/repaired.json"):
        generated = {
            "requests": [{"job_id": "video-shot-a", "shot_id": "shot-a", "engine": "wan",
                          "backend": "comfyui-workflow"}],
            "results": [{"job_id": "video-shot-a", "status": "succeeded",
                         "output_uri": str(self.root / "repair-output" / "wan" / "shot-a.mp4")}],
        }
        with patch("production.shot_repair_executor._build_execution_schedule",
                   return_value=[{"batch": 1, "task_ids": ["video:shot-a", "encode:shot-a"]}]), \
             patch("production.shot_repair_executor.execute_hybrid", return_value=generated) as execute:
            result = execute_approved_repairs(
                self.root, **self.paths, blender_manifest_path=None,
                output_dir=Path(output), replacement_manifest_path=Path(manifest),
                backend="comfyui-workflow",
            )
        return result, execute

    def test_only_approved_shot_is_sent_to_hybrid_executor(self):
        result, execute = self.invoke()
        args = execute.call_args.args
        self.assertEqual([x["shot_id"] for x in args[1]["shots"]], ["shot-a"])
        self.assertEqual({x["shot_id"] for x in args[2]["route_decisions"]}, {"shot-a"})
        self.assertTrue(execute.call_args.kwargs["approved"])
        self.assertTrue(execute.call_args.kwargs["execute"])
        self.assertFalse(result["neighbor_shots_regenerated"])

    def test_original_manifest_is_unchanged_and_old_clip_is_preserved(self):
        original = self.paths["source_manifest_path"].read_text(encoding="utf-8")
        result, _ = self.invoke()
        self.assertEqual(self.paths["source_manifest_path"].read_text(encoding="utf-8"), original)
        output = json.loads((self.root / result["replacement_manifest"]).read_text(encoding="utf-8"))
        self.assertEqual(output["results"][0]["output_uri"],
                         str(self.root / "repair-output" / "wan" / "shot-a.mp4"))
        self.assertEqual(output["results"][1]["output_uri"], "old/shot-b.mp4")
        self.assertEqual(output["replaced_versions"][0]["result"]["output_uri"], "old/shot-a.mp4")

    def test_stale_approval_fingerprint_is_rejected_before_execution(self):
        self.approval["repair_plan_fingerprint"] = "stale"
        self.write("approval.json", self.approval)
        with patch("production.shot_repair_executor.execute_hybrid") as execute:
            with self.assertRaisesRegex(ValueError, "fingerprint"):
                self.invoke(output="repair-output-second", manifest="versions/repaired-second.json")
            execute.assert_not_called()

    def test_engine_route_mismatch_is_rejected_before_execution(self):
        self.resource["route_decisions"][0]["execution_engine"] = "blender"
        self.write("resource.json", self.resource)
        with patch("production.shot_repair_executor.execute_hybrid") as execute:
            with self.assertRaisesRegex(ValueError, "engine"):
                self.invoke()
            execute.assert_not_called()

    def test_attempt_history_prevents_replaying_the_same_approved_plan(self):
        self.invoke()
        with patch("production.shot_repair_executor.execute_hybrid") as execute:
            with self.assertRaisesRegex(ValueError, "stale"):
                self.invoke(output="repair-output-second", manifest="versions/repaired-second.json")
            execute.assert_not_called()

    def test_failed_repair_does_not_publish_replacement_manifest(self):
        generated = {"requests": [{"job_id": "video-shot-a", "shot_id": "shot-a"}],
                     "results": [{"job_id": "video-shot-a", "status": "failed"}]}
        with patch("production.shot_repair_executor._build_execution_schedule",
                   return_value=[{"batch": 1, "task_ids": ["video:shot-a", "encode:shot-a"]}]), \
             patch("production.shot_repair_executor.execute_hybrid", return_value=generated):
            with self.assertRaisesRegex(RuntimeError, "failed"):
                execute_approved_repairs(
                    self.root, **self.paths, blender_manifest_path=None,
                    output_dir=Path("repair-failed"), replacement_manifest_path=Path("versions/failed.json"),
                )
        self.assertFalse((self.root / "versions/failed.json").exists())


if __name__ == "__main__":
    unittest.main()
