import unittest
from production.script_quality import validate_story_lock, validate_screenplay, editorial_gate

def heading(line):
    return line.strip().startswith(("INT.","EXT.","INT/EXT.","I/E."))

class ScriptQualityTests(unittest.TestCase):
    def setUp(self):
        self.lock={"characters":[{"name":"MAYA","aliases":["MAY"]},{"name":"DANIEL"}],
                   "scene_plan":[{"scene":1,"heading":"INT. APARTMENT - NIGHT","location":"APARTMENT","characters":["MAYA"],"objective":"Find clue","conflict":"Door locked","turn":"Phone rings"}]}
    def test_story_lock_requires_exact_scene_contracts(self):
        self.assertEqual(validate_story_lock(self.lock,1),[])
        self.assertTrue(validate_story_lock(self.lock,2))
    def test_story_lock_rejects_unregistered_cast(self):
        bad={**self.lock,"scene_plan":[{**self.lock["scene_plan"][0],"characters":["STRANGER"]}]}
        self.assertTrue(validate_story_lock(bad,1))
    def test_screenplay_flags_unregistered_character_cues(self):
        script="INT. APARTMENT - NIGHT\n\nMAYA\nI found it.\n\nUNKNOWN GUY\nGive it back."
        result=validate_screenplay(script,self.lock,1,heading)
        self.assertIn("UNKNOWN GUY",result["unregistered_character_cues"])
    def test_editorial_gate_rejects_low_score_and_critical_issues(self):
        ok,flags=editorial_gate({"decision":"approve","overall_score":4,"categories":{"story":4}})
        self.assertTrue(ok); self.assertFalse(flags)
        ok,flags=editorial_gate({"decision":"approve","overall_score":4,"categories":{"story":2}})
        self.assertFalse(ok)
        ok,flags=editorial_gate({"decision":"approve","overall_score":5,"critical_issues":["Contradiction"]})
        self.assertFalse(ok)

if __name__=="__main__": unittest.main()
