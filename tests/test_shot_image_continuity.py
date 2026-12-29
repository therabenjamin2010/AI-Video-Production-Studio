import unittest

from generation.shot_image_runner import build_shot_image_plan


class ShotImageContinuityTests(unittest.TestCase):
    def shot(self, characters=None, location="room-a"):
        return {
            "shot_id": "shot-1",
            "project_id": "project-1",
            "continuity": {
                "character_ids": characters or ["character-a", "character-b"],
                "location_id": location,
            },
            "camera": {"shot_size": "medium", "angle": "eye-level"},
            "generation": {"image_prompt": "Two people speak in an archive."},
        }

    def test_all_approved_character_locks_and_environment_locks_are_added(self):
        plan = build_shot_image_plan(
            [self.shot()],
            reference_map={"character-a": "characters/a.png", "room-a": "environments/room.png"},
            character_bibles=[
                {"character_id": "character-a", "display_name": "Mara", "status": "approved",
                 "visual_identity": {"face": "oval face", "hair": "short black curls",
                                     "wardrobe_baseline": "dark green coat"}},
                {"character_id": "character-b", "display_name": "Jon", "status": "approved",
                 "visual_identity": {"face": "square jaw", "hair": "close-cropped hair",
                                     "wardrobe_baseline": "tan linen jacket"}},
            ],
            environment_bibles=[
                {"location_id": "room-a", "display_name": "Old Archive", "status": "approved",
                 "environment_identity": {"architecture": "Gothic stone arches",
                                          "lighting_baseline": "cool window light",
                                          "locked_attributes": ["iron spiral staircase"]}}
            ],
        )
        asset = plan["assets"][0]
        self.assertIn("Mara", asset["prompt"])
        self.assertIn("short black curls", asset["prompt"])
        self.assertIn("Jon", asset["prompt"])
        self.assertIn("tan linen jacket", asset["prompt"])
        self.assertIn("Gothic stone arches", asset["prompt"])
        self.assertIn("iron spiral staircase", asset["prompt"])
        # The image model still receives one conditioning image; text locks cover all cast members.
        self.assertEqual(asset["reference_image_filename"], "characters/a.png")

    def test_unapproved_character_and_environment_traits_are_excluded(self):
        plan = build_shot_image_plan(
            [self.shot(characters=["character-a"])],
            character_bibles=[
                {"character_id": "character-a", "status": "needs_review",
                 "visual_identity": {"face": "unverified face"}}
            ],
            environment_bibles=[
                {"location_id": "room-a", "status": "draft",
                 "environment_identity": {"architecture": "unapproved architecture"}}
            ],
        )
        prompt = plan["assets"][0]["prompt"]
        self.assertNotIn("unverified face", prompt)
        self.assertNotIn("unapproved architecture", prompt)

    def test_missing_bible_files_remain_backward_compatible(self):
        plan = build_shot_image_plan([self.shot(characters=["character-a"])])
        self.assertEqual(plan["assets"][0]["prompt"], "Two people speak in an archive. Camera composition: medium, eye-level.")


if __name__ == "__main__":
    unittest.main()
