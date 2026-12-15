import unittest

from production.changji_import import map_changji_storyboard


class ChangJiImportTests(unittest.TestCase):
    def setUp(self):
        self.story = {
            "premise": "A missing letter reunites two friends.",
            "characters": [
                {"char_id": "c_ada", "name": "Ada"},
                {"char_id": "c_ben", "name": "Ben"},
            ],
            "locations": [
                {"name": "train_station", "what": "Old station", "when": "night"}
            ],
            "chapters": [
                {"chapter_id": "ch01", "title": "The Letter"}
            ],
        }
        self.shots = {
            "ep_01": [
                {
                    "shot_id": "ep_01_sh001", "scene_id": "s1",
                    "visual_desc": "Ada waits beneath the station clock.",
                    "first_frame_prompt": "Night station, Ada waiting under a clock.",
                    "motion_prompt": "Slow push in as rain falls.",
                    "duration_s": 5, "shot_size": "LS",
                    "camera_angle": "eye_level", "camera_move": "push_in",
                    "location_id": "train_station",
                    "characters": [
                        {"char_id": "c_ada", "expression": "worried",
                         "action": "looks at the clock", "wardrobe_state": "default"}
                    ],
                    "dialogue": [
                        {"char_id": "c_ada", "text": "You came back.", "emotion": "relieved"}
                    ],
                    "beat": "reunion",
                },
                {
                    "shot_id": "ep_01_sh002", "scene_id": "s1",
                    "visual_desc": "Ben steps into the light.",
                    "first_frame_prompt": "Ben stands in the station entrance.",
                    "motion_prompt": "He takes one careful step forward.",
                    "duration_s": 4, "shot_size": "MCU",
                    "camera_angle": "low", "camera_move": "handheld",
                    "location_id": "train_station",
                    "characters": [
                        {"char_id": "c_ben", "expression": "nervous",
                         "action": "steps forward", "wardrobe_state": "default"}
                    ],
                    "dialogue": [
                        {"char_id": "c_ben", "text": "I promised I would.", "emotion": "soft"}
                    ],
                },
            ]
        }

    def test_maps_storyboard_to_studio_scene_and_shot_records(self):
        result = map_changji_storyboard(
            "letter-film", "The Letter", self.story, self.shots,
            screenplay_text="ADA: You came back.", visual_style="cinematic_realism",
            aspect_ratio="16:9",
        )
        self.assertEqual(len(result["scenes"]), 1)
        self.assertEqual(len(result["shots"]), 2)
        scene = result["scenes"][0]
        self.assertEqual(scene["shot_ids"], [s["shot_id"] for s in result["shots"]])
        self.assertEqual(scene["estimated_duration_seconds"], 9.0)
        self.assertEqual(scene["dialogue_blocks"][0]["text"], "You came back.")
        first = result["shots"][0]
        self.assertEqual(first["camera"]["shot_size"], "wide")
        self.assertEqual(first["camera"]["movement"], "dolly_in")
        self.assertEqual(first["generation"]["video_prompt"], "Slow push in as rain falls.")
        self.assertEqual(result["production_status"], "imported_review_required")
        self.assertFalse(result["automatic_generation_performed"])

    def test_preserves_scene_order_across_episodes(self):
        shots = {
            "ep_01": self.shots["ep_01"],
            "ep_02": [dict(self.shots["ep_01"][0], shot_id="ep_02_sh001", scene_id="s1")],
        }
        result = map_changji_storyboard("letter-film", "The Letter", self.story, shots)
        self.assertEqual(len(result["scenes"]), 2)
        self.assertNotEqual(result["scenes"][0]["scene_id"], result["scenes"][1]["scene_id"])
        self.assertEqual(result["source"]["episode_ids"], ["ep_01", "ep_02"])

    def test_rejects_bad_duration_and_empty_exports(self):
        bad = {"ep_01": [dict(self.shots["ep_01"][0], duration_s=0)]}
        with self.assertRaises(ValueError):
            map_changji_storyboard("letter-film", "The Letter", self.story, bad)
        with self.assertRaises(ValueError):
            map_changji_storyboard("letter-film", "The Letter", self.story, {"ep_01": []})

    def test_accepts_actual_changji_readonly_api_shape(self):
        actual_shot = {
            "shot_id": "ep01_sh001", "scene_id": "s1", "order": 0,
            "location_id": "loc_station", "char_ids": ["c_ada"],
            "shot_size": "MS", "camera_angle": "eye_level",
            "camera_move": "push_in", "first_frame_prompt": "Ada waits.",
            "motion_prompt": "Camera slowly pushes in.",
            "negative_prompt": "", "duration_s": 5.0,
            "visual_desc": "Ada waits at the station.",
            "dialogue": [{"char_id": "c_ada", "text": "I am here.", "duration_s": None}],
            "beat": "reveal", "continuity_notes": "Keep her bag on the left.",
        }
        assets = {
            "characters": [{"char_id": "c_ada", "name": "Ada"}],
            "locations": [{"location_id": "loc_station", "name": "Train station"}],
        }
        result = map_changji_storyboard(
            "letter-film", "The Letter", self.story,
            {"ep01": {"shots": [actual_shot], "shots_stale": False}},
            project_data=assets,
        )
        self.assertEqual(result["shots"][0]["continuity"]["character_ids"], ["c-ada"])
        self.assertEqual(result["scenes"][0]["location_id"], "loc-station")
        self.assertEqual(result["scenes"][0]["slugline"], "Train station")
        self.assertEqual(result["scenes"][0]["dialogue_blocks"][0]["text"], "I am here.")

    def test_rejects_invalid_project_id(self):
        with self.assertRaises(ValueError):
            map_changji_storyboard("../bad", "The Letter", self.story, self.shots)


if __name__ == "__main__":
    unittest.main()
