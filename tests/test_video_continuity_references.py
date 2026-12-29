import unittest

from generation.video_runner import build_video_requests


class VideoContinuityReferenceTests(unittest.TestCase):
    def shot(self, shot_id="shot-1", characters=None, location="room-a", generation=None):
        return {
            "shot_id": shot_id,
            "project_id": "project-1",
            "scene_id": "scene-1",
            "duration_seconds": 1.0,
            "visual_action": "A character walks through the room.",
            "camera": {},
            "continuity": {
                "character_ids": characters or ["character-a"],
                "location_id": location,
            },
            "generation": generation or {"video_prompt": "A character walks through the room."},
        }

    def test_shot_keyframe_takes_priority_over_character_master(self):
        request = build_video_requests(
            [self.shot()], shot_reference_map={"shot-1": "keyframes/shot-1.png"},
            reference_map={"character-a": "characters/character-a.png"},
        )[0]
        self.assertEqual(request.reference_image_filename, "keyframes/shot-1.png")
        self.assertEqual(request.reference_image_source, "shot_keyframe")

    def test_character_master_is_used_when_shot_keyframe_is_missing(self):
        request = build_video_requests(
            [self.shot()], reference_map={"character-a": "characters/character-a.png"},
        )[0]
        self.assertEqual(request.reference_image_filename, "characters/character-a.png")
        self.assertEqual(request.reference_image_source, "character_master")

    def test_environment_master_is_used_when_character_reference_is_missing(self):
        request = build_video_requests(
            [self.shot(characters=["unknown-character"])],
            reference_map={"room-a": "environments/room-a.png"},
        )[0]
        self.assertEqual(request.reference_image_filename, "environments/room-a.png")
        self.assertEqual(request.reference_image_source, "environment_master")

    def test_explicit_shot_reference_overrides_reference_maps(self):
        request = build_video_requests(
            [self.shot(generation={"video_prompt": "Walk.", "reference_image_filename": "approved/final.png"})],
            shot_reference_map={"shot-1": "keyframes/shot-1.png"},
            reference_map={"character-a": "characters/character-a.png"},
        )[0]
        self.assertEqual(request.reference_image_filename, "approved/final.png")
        self.assertEqual(request.reference_image_source, "explicit_shot")

    def test_per_shot_local_image_is_recorded_as_reference_source(self):
        request = build_video_requests(
            [self.shot(generation={"video_prompt": "Walk.", "reference_image_path": "assets/refs/shot.png"})]
        )[0]
        self.assertEqual(request.reference_image_source, "shot_local_image")
        self.assertEqual(request.reference_image_path, "assets/refs/shot.png")

    def test_missing_reference_is_left_visible_for_i2v_preflight(self):
        request = build_video_requests([self.shot()])[0]
        self.assertIsNone(request.reference_image_filename)
        self.assertIsNone(request.reference_image_source)


if __name__ == "__main__":
    unittest.main()
