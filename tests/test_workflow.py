import unittest
from production.workflow import build_workflow


class IntegratedWorkflowTests(unittest.TestCase):
    def test_builds_dependency_ordered_workflow_with_gates(self):
        workflow = build_workflow({"project_id": "film-1", "screenplay": "script.fountain",
            "approved_voice_cast": "approved_cast.json", "audio_asset_catalog": "audio_catalog.json",
            "backends": {"image": "comfyui", "video": "comfyui-workflow", "tts": "piper"},
            "image_checkpoint": "local.safetensors", "video_workflow_template": "wan-workflow.json"})
        ids = [stage["id"] for stage in workflow["stages"]]
        self.assertIn("creative_approval", ids)
        self.assertIn("reference_bridge", ids)
        self.assertIn("shot_reference_bridge", ids)
        self.assertIn("video_approval", ids)
        self.assertIn("film_assembly", ids)
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        self.assertIn("shot_reference_bridge", stages["video_clips"]["depends_on"])
        self.assertEqual(stages["film_assembly"]["depends_on"], ["video_approval", "audio_qc"])

    def test_missing_model_configuration_does_not_fake_real_command(self):
        workflow = build_workflow({"project_id": "film-1", "screenplay": "script.fountain",
            "backends": {"image": "comfyui", "video": "comfyui-workflow"}})
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        self.assertIsNone(stages["reference_images"]["command"])
        self.assertIsNone(stages["video_clips"]["command"])
        self.assertIsNone(stages["film_assembly"]["command"])

    def test_mock_pipeline_does_not_offer_fake_film_assembly(self):
        workflow = build_workflow({"project_id": "film-1", "screenplay": "script.fountain"})
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        self.assertIsNone(stages["film_assembly"]["command"])
        self.assertEqual(stages["reference_images"]["command"][5], "mock")

    def test_voice_catalog_adds_explicit_cast_approval_stage(self):
        workflow = build_workflow({"project_id": "p", "screenplay": "s", "voice_catalog": "voices.json"})
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        self.assertIn("voice_cast_recommendations", stages)
        self.assertIn("voice_cast_approval", stages)
        self.assertEqual(stages["voice_synthesis"]["depends_on"], ["voice_cast_approval"])
        self.assertEqual(stages["voice_cast_approval"]["approval_file"], "approvals/voice-cast.json")

    def test_invalid_backend_rejected(self):
        with self.assertRaises(ValueError):
            build_workflow({"project_id": "p", "screenplay": "s",
                            "backends": {"video": "cloud-paid-api"}})


if __name__ == "__main__":
    unittest.main()
