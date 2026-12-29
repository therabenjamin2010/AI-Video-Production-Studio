import unittest
from production.video_quality import QUALITY_PROFILES, apply_video_quality_profile, get_video_quality_profile

class VideoQualityProfileTests(unittest.TestCase):
    def test_profiles_have_distinct_targets(self):
        a=get_video_quality_profile("balanced"); b=get_video_quality_profile("maximum")
        self.assertLess(a["width"]*a["height"], b["width"]*b["height"]); self.assertLess(a["fps"], b["fps"])
    def test_defaults_are_applied(self):
        x=apply_video_quality_profile({"duration_seconds":4}, "maximum")
        self.assertEqual((x["width"],x["height"],x["fps"]),(1280,720,24)); self.assertEqual(x["quality_mode"],"maximum")
    def test_explicit_overrides_win(self):
        x=apply_video_quality_profile({"width":640,"fps":12}, "maximum")
        self.assertEqual((x["width"],x["height"],x["fps"]),(640,720,12))
    def test_invalid_mode_rejected(self):
        with self.assertRaises(ValueError): get_video_quality_profile("ultra")
    def test_profile_copy_isolated(self):
        x=get_video_quality_profile("balanced"); x["width"]=1
        self.assertEqual(QUALITY_PROFILES["balanced"]["width"],832)

if __name__ == "__main__": unittest.main()
