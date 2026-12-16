import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.scene_to_shot_pipeline import build_scene_to_shot_plan
from production.scene_generation_bridge import prepare_scene_generation_jobs


SCRIPT = """Title: Bridge Test

INT. ROOM - DAY

A person enters the room.

MARA
Hello there.
"""


class SceneGenerationBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        build_scene_to_shot_plan(self.root, {
            "project_id": "bridge-film", "title": "Bridge Film",
            "screenplay_text": SCRIPT, "visual_style": "cinematic_photoreal",
            "aspect_ratio": "16:9", "fps": 24, "shots_per_scene": 1,
        })

    def tearDown(self):
        self.temp.cleanup()

    def payload(self, **changes):
        value = {
            "project_id": "bridge-film", "engines": ["image", "video"],
            "job_id_prefix": "bridge-run",
            "server": "http://127.0.0.1:8188",
            "image_model_path": "ComfyUI/models/checkpoints/image.safetensors",
            "video_model_path": "models/wan.safetensors",
            "workflow_template_path": "workflows/wan-template.json",
        }
        value.update(changes)
        return value

    @patch("production.generation_launcher.prepare_generation_job")
    def test_converts_package_jobs_to_launcher_requests_without_approval(self, prepare):
        prepare.side_effect = lambda root, payload: {"job": {
            "job_id": payload["job_id"], "status": "awaiting_approval"}}
        result = prepare_scene_generation_jobs(self.root, self.payload())
        self.assertEqual(result["status"], "prepared_review_required")
        self.assertEqual(result["report"]["summary"]["prepared"], 2)
        self.assertEqual(prepare.call_count, 2)
        sent = [call.args[1] for call in prepare.call_args_list]
        self.assertEqual({x["engine"] for x in sent}, {"image", "video"})
        self.assertEqual({x["shot_id"] for x in sent}, {x["shot_id"] for x in sent})
        self.assertTrue(all(x["project_id"] == "bridge-film" for x in sent))
        self.assertTrue(all(x["scene_id"] and x["shot_id"] for x in sent))
        self.assertTrue(all(x["job_id"].startswith("bridge-run-") for x in sent))
        package = __import__("json").loads(
            (self.root / "build/scene-to-shot/bridge-film/production_package.json").read_text())
        self.assertFalse(package["automatic_approval_performed"])
        self.assertFalse(package["automatic_execution_performed"])
        self.assertEqual(package["generation_jobs"][0]["queue_status"], "awaiting_approval")

    @patch("production.generation_launcher.prepare_generation_job")
    def test_preserves_openvideostudio_continuity_metadata_for_worker(self, prepare):
        prepare.side_effect = lambda root, payload: {"job": {
            "job_id": payload["job_id"], "status": "awaiting_approval"}}
        package_path = self.root / "build/scene-to-shot/bridge-film/production_package.json"
        package = __import__("json").loads(package_path.read_text())
        shot = package["shots"][0]
        shot["generation"]["reference_asset_ids"] = ["mara-ref", "room-ref"]
        shot["generation"]["continuity_lock_applied"] = True
        package_path.write_text(__import__("json").dumps(package))
        prepare_scene_generation_jobs(self.root, self.payload())
        sent = [call.args[1] for call in prepare.call_args_list]
        self.assertTrue(all(x["shot_metadata"]["reference_asset_ids"] == ["mara-ref", "room-ref"] for x in sent))
        self.assertTrue(all(x["shot_metadata"]["continuity_lock_applied"] for x in sent))
        self.assertTrue(all(x["shot_metadata"]["aspect_ratio"] == "16:9" for x in sent))

    @patch("production.generation_launcher.prepare_generation_job")
    def test_partial_failures_are_reported_per_job(self, prepare):
        prepare.side_effect = [ValueError("model not installed"), {"job": {"status": "awaiting_approval"}}]
        result = prepare_scene_generation_jobs(self.root, self.payload(engines=["image", "video"]))
        self.assertEqual(result["status"], "partially_prepared_review_required")
        self.assertEqual(result["report"]["summary"], {
            "prepared": 1, "failed": 1, "selected_shots": 1, "engines": ["image", "video"]})

    def test_requires_exact_model_paths_and_workflow(self):
        with self.assertRaisesRegex(ValueError, "image_model_path is required"):
            prepare_scene_generation_jobs(self.root, self.payload(image_model_path=""))
        with self.assertRaisesRegex(ValueError, "workflow_template_path"):
            prepare_scene_generation_jobs(self.root, self.payload(engines=["video"], workflow_template_path=""))

    def test_rejects_unknown_shot_ids_and_unsafe_prefix(self):
        with self.assertRaisesRegex(ValueError, "exist"):
            prepare_scene_generation_jobs(self.root, self.payload(shot_ids=["missing-shot"]))
        with self.assertRaisesRegex(ValueError, "job_id_prefix"):
            prepare_scene_generation_jobs(self.root, self.payload(job_id_prefix="../escape"))

    @patch("production.generation_launcher.prepare_generation_job")
    def test_can_prepare_only_selected_engine_and_shots(self, prepare):
        prepare.return_value = {"job": {"status": "awaiting_approval"}}
        package = __import__("json").loads(
            (self.root / "build/scene-to-shot/bridge-film/production_package.json").read_text())
        shot_id = package["shots"][0]["shot_id"]
        result = prepare_scene_generation_jobs(self.root, self.payload(
            engines=["image"], shot_ids=[shot_id]))
        self.assertEqual(result["report"]["summary"]["prepared"], 1)
        self.assertEqual(prepare.call_args.args[1]["engine"], "image")


if __name__ == "__main__":
    unittest.main()
