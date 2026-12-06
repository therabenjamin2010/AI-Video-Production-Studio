import unittest

from storyboard.planner import build_shot_plan


class StoryboardPlannerTests(unittest.TestCase):
    def setUp(self):
        self.scene = {
            "project_id": "sample-short-film",
            "scene_id": "scene-001",
            "summary": "Mara enters the abandoned workshop during a blackout.",
            "action": "Mara follows a strange blue light toward the workbench.",
            "location_id": "old-workshop",
            "character_ids": ["mara-mechanic"],
            "estimated_duration_seconds": 40,
        }

    def test_generates_valid_number_of_ordered_shots(self):
        shots = build_shot_plan(self.scene)
        self.assertEqual(len(shots), 5)
        self.assertEqual([s["order"] for s in shots], [1, 2, 3, 4, 5])
        self.assertAlmostEqual(sum(s["duration_seconds"] for s in shots), 40)

    def test_shot_records_include_required_storyboard_fields(self):
        for shot in build_shot_plan(self.scene, shot_count=3):
            for key in ("schema_version", "shot_id", "project_id", "scene_id",
                        "order", "purpose", "duration_seconds", "visual_action",
                        "camera", "generation", "status"):
                self.assertIn(key, shot)
            self.assertIn("image_prompt", shot["generation"])
            self.assertIn("video_prompt", shot["generation"])

    def test_rejects_missing_scene_summary(self):
        scene = dict(self.scene)
        del scene["summary"]
        with self.assertRaises(ValueError):
            build_shot_plan(scene)

    def test_rejects_non_positive_duration(self):
        scene = dict(self.scene, estimated_duration_seconds=0)
        with self.assertRaises(ValueError):
            build_shot_plan(scene)

    def test_rejects_invalid_shot_count(self):
        with self.assertRaises(ValueError):
            build_shot_plan(self.scene, shot_count=6)


if __name__ == "__main__":
    unittest.main()
