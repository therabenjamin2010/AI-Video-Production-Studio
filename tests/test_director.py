import unittest
from production.director import build_director_plan, infer_mood


class DirectorPlanTests(unittest.TestCase):
    def setUp(self):
        self.scenes=[{"scene_id":"s1","summary":"Mara enters the abandoned workshop during a blackout.",
                      "action":"She hears a strange whisper and follows footsteps.",
                      "time_of_day":"night","dialogue_blocks":[{"parenthetical":"whispering"}]}]
        self.shots=[{"shot_id":"s1-shot-1","scene_id":"s1","order":1,"purpose":"Reveal the workshop",
                     "visual_action":"Mara opens the heavy door.","camera":{"shot_size":"wide"}}]

    def test_infers_mood_and_generates_director_notes(self):
        plan=build_director_plan(self.scenes,self.shots)
        self.assertEqual(plan["planning_mode"],"transparent_rule_based")
        self.assertFalse(plan["model_inference_performed"])
        self.assertEqual(plan["scenes"][0]["dramatic_mood"],"suspense")
        self.assertIn("whispering",plan["scenes"][0]["performance_direction"])
        self.assertTrue(plan["shots"][0]["sound_cues"])
        self.assertIn("low-key",plan["shots"][0]["lighting_direction"])

    def test_neutral_when_no_keyword_signal(self):
        mood, confidence=infer_mood({"summary":"A person sits in a room.","action":"They wait."})
        self.assertEqual(mood,"neutral")
        self.assertEqual(confidence,0.0)

    def test_rejects_unknown_scene_reference(self):
        with self.assertRaisesRegex(ValueError,"unknown scene"):
            build_director_plan(self.scenes,[{"shot_id":"bad","scene_id":"missing"}])

    def test_rejects_duplicate_shot_ids(self):
        with self.assertRaisesRegex(ValueError,"unique"):
            build_director_plan(self.scenes,[{"shot_id":"same","scene_id":"s1"},{"shot_id":"same","scene_id":"s1"}])


if __name__=="__main__": unittest.main()
