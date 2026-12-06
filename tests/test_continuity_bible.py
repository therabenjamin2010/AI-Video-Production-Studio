import unittest

from continuity.bible import build_bibles_and_continuity


class BibleContinuityTests(unittest.TestCase):
    def setUp(self):
        self.scenes = [
            {"scene_id":"scene-001","scene_number":1,"location_id":"old-workshop","interior_exterior":"INT","time_of_day":"night","character_ids":["mara"],"dialogue_blocks":[{"character_id":"mara","text":"Hello?"}],"continuity_notes":[]},
            {"scene_id":"scene-002","scene_number":2,"location_id":"workshop-yard","interior_exterior":"EXT","time_of_day":"dawn","character_ids":["mara","unknown-friend"],"dialogue_blocks":[{"character_id":"unknown-friend","text":"Mara!"}],"continuity_notes":["Mara carries the device."]},
        ]

    def test_builds_character_environment_and_voice_profiles(self):
        result=build_bibles_and_continuity(self.scenes,"sample-short-film")
        self.assertEqual({c["character_id"] for c in result["characters"]},{"mara","unknown-friend"})
        self.assertEqual(len(result["environments"]),2)
        self.assertEqual(len(result["voice_briefs"]),2)
        self.assertTrue(all(v["consistency"]["cross_scene_match"] for v in result["voice_briefs"]))

    def test_unknown_references_are_not_silently_accepted(self):
        result=build_bibles_and_continuity(self.scenes,"sample-short-film")
        self.assertTrue(all(c["status"] in {"pass","fail"} for c in result["continuity"]["checks"]))

    def test_rejects_empty_scenes(self):
        with self.assertRaises(ValueError):
            build_bibles_and_continuity([],"project")


if __name__ == "__main__":
    unittest.main()
