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

    def test_camera_motion_plan_has_normalized_dolly_keyframes(self):
        shots = build_shot_plan(self.scene)
        dolly_in = shots[3]["camera"]["motion_plan"]
        dolly_out = shots[4]["camera"]["motion_plan"]
        self.assertEqual([x["progress"] for x in dolly_in["keyframes"]], [0.0, 0.5, 1.0])
        self.assertEqual([x["distance_scale"] for x in dolly_in["keyframes"]], [1.0, 0.93, 0.86])
        self.assertEqual([x["distance_scale"] for x in dolly_out["keyframes"]], [0.86, 0.93, 1.0])
        self.assertTrue(dolly_in["subject_lock"])
        self.assertIn("motion plan", shots[3]["generation"]["video_prompt"])

    def test_tracking_plan_requires_subject_motion_instead_of_guessing_coordinates(self):
        shot = build_shot_plan(self.scene, shot_count=2)[1]
        plan = shot["camera"]["motion_plan"]
        self.assertEqual(plan["type"], "tracking")
        self.assertEqual(plan["path_source"], "tracked_subject_motion")
        self.assertEqual(plan["keyframes"], [])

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


    def test_structured_3d_hints_are_carried_to_each_shot(self):
        scene = dict(self.scene,
            production_requirements={"requires_precise_3d_geometry": True},
            reusable_3d_asset_ids=["hero-character"],
        )
        shots = build_shot_plan(scene, shot_count=2)
        self.assertTrue(all(shot["production_requirements"]["requires_precise_3d_geometry"] for shot in shots))
        self.assertTrue(all(shot["reusable_3d_asset_ids"] == ["hero-character"] for shot in shots))

    def test_rejects_invalid_structured_3d_hints(self):
        scene = dict(self.scene, production_requirements={"unknown_flag": True})
        with self.assertRaisesRegex(ValueError, "unsupported keys"):
            build_shot_plan(scene)
        scene = dict(self.scene, reusable_3d_asset_ids=["hero", "hero"])
        with self.assertRaisesRegex(ValueError, "unique non-empty strings"):
            build_shot_plan(scene)

if __name__ == "__main__":
    unittest.main()
