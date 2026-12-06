import unittest
from continuity.engine import build_continuity_report

class ContinuityEngineTests(unittest.TestCase):
    def setUp(self):
        self.scenes = [{"scene_id":"sc1","scene_number":1,"location_id":"room","character_ids":["maya"],"time_of_day":"night","continuity_notes":["She holds the key."]},
                       {"scene_id":"sc2","scene_number":2,"location_id":"room","character_ids":["maya"],"time_of_day":"night","continuity_notes":[]}]
        self.shots = [{"shot_id":"sh1","scene_id":"sc1","continuity":{"character_ids":["maya"],"location_id":"room"},"camera":{"composition":"Maintain left-to-right screen direction."},"generation":{"reference_asset_ids":["ref-maya"],"visual_style_id":"anime"}}]
        self.characters = [{"character_id":"maya","voice_profile_id":"voice-maya","status":"approved","visual_identity":{"face":"oval face","hair":"black braids","wardrobe_baseline":"blue jacket","reference_asset_ids":["ref-maya"]}}]
        self.environments = [{"location_id":"room","status":"approved","environment_identity":{"locked_attributes":["brick walls","north window"],"reference_asset_ids":["ref-room"]}}]
        self.profiles = [{"profile_id":"profile-maya","subject_id":"maya","identity_lock":["same oval face"],"wardrobe_lock":["blue jacket"],"reference_asset_ids":["ref-maya"]}]

    def test_clean_records_pass_without_issues(self):
        report=build_continuity_report(self.scenes,self.shots,self.characters,self.environments,self.profiles)
        self.assertEqual(report["summary"]["error_count"],0)
        self.assertEqual(report["shot_states"][0]["visual_style_id"],"anime")
        self.assertEqual(report["scene_states"][0]["character_states"][0]["voice_profile_id"],"voice-maya")

    def test_flags_unapproved_baselines_and_missing_profiles(self):
        self.characters[0]["status"]="needs_review"
        report=build_continuity_report(self.scenes,self.shots,self.characters,self.environments,[])
        codes={i["code"] for i in report["issues"]}
        self.assertIn("character_baseline_incomplete",codes)
        self.assertIn("missing_character_consistency_profile",codes)

    def test_flags_missing_voice_and_unknown_entities(self):
        self.characters[0]["voice_profile_id"]=""
        self.scenes[0]["character_ids"].append("ghost")
        report=build_continuity_report(self.scenes,self.shots,self.characters,self.environments,self.profiles)
        codes={i["code"] for i in report["issues"]}
        self.assertIn("missing_voice_profile_id",codes)
        self.assertIn("unknown_character",codes)

    def test_detects_duplicate_character_bible_ids(self):
        self.characters.append({"character_id":"maya","voice_profile_id":"voice-new","status":"approved","visual_identity":{}})
        report=build_continuity_report(self.scenes,self.shots,self.characters,self.environments,self.profiles)
        codes={i["code"] for i in report["issues"]}
        self.assertIn("duplicate_character_bible_id",codes)
        self.assertFalse(report["summary"]["ready_for_review"])

    def test_rejects_empty_scene_list(self):
        with self.assertRaises(ValueError):
            build_continuity_report([],[],[],[])

if __name__ == "__main__":
    unittest.main()
