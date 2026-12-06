import unittest

from generation.mock_image import MockImageAdapter
from generation.shot_image_runner import build_shot_image_plan, run_shot_image_generation


class ShotImageRunnerTests(unittest.TestCase):
    def setUp(self):
        self.shots = [{
            "shot_id": "scene-01-shot-01", "project_id": "film-01", "scene_id": "scene-01",
            "visual_action": "Mara enters the workshop.",
            "camera": {"shot_size": "wide", "angle": "eye_level", "movement": "tracking"},
            "continuity": {"character_ids": ["mara"], "location_id": "workshop"},
            "generation": {"image_prompt": "Cinematic frame of Mara entering.",
                           "negative_prompt": "identity drift",
                           "reference_asset_ids": ["mara-ref", "workshop-ref"]},
        }]

    def test_builds_keyframe_per_shot_and_adds_camera(self):
        plan = build_shot_image_plan(self.shots)
        asset = plan["assets"][0]
        self.assertEqual(asset["asset_id"], "keyframe-scene-01-shot-01")
        self.assertIn("tracking", asset["prompt"])
        self.assertEqual(asset["input_reference_asset_ids"], ["mara-ref", "workshop-ref"])

    def test_reference_map_resolves_character_before_location(self):
        plan = build_shot_image_plan(self.shots, reference_map={
            "mara": "mara.png", "workshop": "workshop.png"
        })
        self.assertEqual(plan["assets"][0]["reference_image_filename"], "mara.png")

    def test_location_reference_is_used_when_no_character_reference(self):
        shot = dict(self.shots[0])
        shot["continuity"] = {"character_ids": [], "location_id": "workshop"}
        plan = build_shot_image_plan([shot], reference_map={"workshop": "workshop.png"})
        self.assertEqual(plan["assets"][0]["reference_image_filename"], "workshop.png")

    def test_mock_keyframes_are_not_claimed_as_real_images(self):
        manifest = run_shot_image_generation(self.shots, MockImageAdapter())
        self.assertEqual(manifest["results"][0]["status"], "simulated")
        self.assertIsNone(manifest["results"][0]["output_uri"])

    def test_rejects_mixed_projects_and_duplicate_shots(self):
        with self.assertRaises(ValueError):
            build_shot_image_plan(self.shots + [dict(self.shots[0])])
        other = dict(self.shots[0])
        other.update({"shot_id": "scene-02-shot-01", "project_id": "other-project"})
        with self.assertRaises(ValueError):
            build_shot_image_plan(self.shots + [other])


if __name__ == "__main__":
    unittest.main()
