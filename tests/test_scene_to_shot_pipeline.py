import tempfile
import unittest
from pathlib import Path

from production.scene_to_shot_pipeline import build_scene_to_shot_plan


SCREENPLAY = """Title: Test Film

INT. OLD WORKSHOP - NIGHT

Mara pushes open the workshop door. Rain falls outside.

MARA
(whispering)
Hello? Is somebody here?

INT. WORKSHOP - CONTINUOUS

Mara discovers a small glass device.

MARA
What are you?
"""


class SceneToShotPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def payload(self, **overrides):
        value = {
            "project_id": "test-film", "title": "Test Film",
            "screenplay_text": SCREENPLAY, "visual_style": "cinematic_photoreal",
            "aspect_ratio": "9:16", "fps": 24, "shots_per_scene": 2,
        }
        value.update(overrides)
        return value

    def test_builds_ordered_scene_shot_package_without_generation(self):
        result = build_scene_to_shot_plan(self.root, self.payload())
        package = result["package"]
        self.assertEqual(result["scene_count"], 2)
        self.assertEqual(result["shot_count"], 4)
        self.assertEqual(result["generation_job_count"], 8)
        self.assertEqual(package["project"]["aspect_ratio"], "9:16")
        self.assertGreater(package["project"]["canvas"]["height"], package["project"]["canvas"]["width"])
        self.assertFalse(package["automatic_generation_performed"])
        self.assertFalse(package["automatic_voice_synthesis_performed"])
        self.assertTrue(all(x["status"] == "planned_not_submitted" for x in package["generation_jobs"]))
        self.assertTrue((self.root / result["output_dir"] / "production_package.json").is_file())

    def test_stable_voice_id_is_reused_for_all_dialogue_lines(self):
        cast = {"assignments": [{
            "character_id": "mara",
            "voice_profile": {"voice_profile_id": "vp-mara", "voice_id": "piper-en-us-amy",
                              "status": "approved", "provider": "piper", "model_name": "amy.onnx"}
        }]}
        result = build_scene_to_shot_plan(self.root, self.payload(voice_cast=cast))
        requests = result["package"]["dialogue_requests"]
        self.assertGreaterEqual(len(requests), 2)
        self.assertEqual({x["voice_id"] for x in requests}, {"piper-en-us-amy"})
        self.assertEqual({x["character_id"] for x in requests}, {"mara"})
        self.assertEqual(result["package"]["voice_assignments"][0]["status"], "approved")

    def test_unassigned_speaking_character_is_explicitly_flagged(self):
        result = build_scene_to_shot_plan(self.root, self.payload())
        self.assertIn("mara", result["missing_voice_assignments"])
        self.assertEqual(result["package"]["voice_assignments"][0]["status"], "voice_assignment_required")

    def test_custom_aspect_ratio_and_invalid_dimensions(self):
        result = build_scene_to_shot_plan(self.root, self.payload(
            aspect_ratio="custom", aspect_width=1080, aspect_height=1920))
        self.assertEqual(result["package"]["project"]["canvas"]["width"], 1080)
        with self.assertRaises(ValueError):
            build_scene_to_shot_plan(self.root, self.payload(
                aspect_ratio="custom", aspect_width=0, aspect_height=1920))

    def test_rejects_unsafe_project_id_and_invalid_style(self):
        with self.assertRaises(ValueError):
            build_scene_to_shot_plan(self.root, self.payload(project_id="../escape"))
        with self.assertRaises(ValueError):
            build_scene_to_shot_plan(self.root, self.payload(visual_style="not-a-style"))

    def test_creates_scene_aligned_music_and_shot_sound_plans(self):
        result = build_scene_to_shot_plan(self.root, self.payload())
        events = result["package"]["audio_plan"]["events"]
        self.assertTrue(any(x["kind"] == "music" for x in events))
        self.assertTrue(all(x["status"] == "asset_selection_required" for x in events))
        self.assertGreater(result["package"]["audio_plan"]["duration_seconds"], 0)


if __name__ == "__main__":
    unittest.main()
