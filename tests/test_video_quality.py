import unittest
from production.video_quality import QUALITY_PROFILES, apply_video_quality_profile, get_video_quality_profile

class VideoQualityProfileTests(unittest.TestCase):
    def test_profiles_share_model_safe_output_envelope_and_differ_in_steps(self):
        a=get_video_quality_profile("balanced"); b=get_video_quality_profile("maximum")
        self.assertEqual((a["width"],a["height"],a["fps"]),(832,480,16)); self.assertEqual((b["width"],b["height"],b["fps"]),(832,480,16)); self.assertNotEqual(a["inference_steps"],b["inference_steps"])
    def test_defaults_are_applied(self):
        x=apply_video_quality_profile({"duration_seconds":4}, "maximum")
        self.assertEqual((x["width"],x["height"],x["fps"]),(832,480,16)); self.assertEqual(x["quality_mode"],"maximum")
    def test_explicit_overrides_win(self):
        x=apply_video_quality_profile({"width":640,"fps":12}, "maximum")
        self.assertEqual((x["width"],x["height"],x["fps"]),(640,480,12))
    def test_invalid_mode_rejected(self):
        with self.assertRaises(ValueError): get_video_quality_profile("ultra")
    def test_maximum_mode_uses_more_sampling_effort(self):
        self.assertGreater(get_video_quality_profile("maximum")["inference_steps"], get_video_quality_profile("balanced")["inference_steps"])
    def test_profile_copy_isolated(self):
        x=get_video_quality_profile("balanced"); x["width"]=1
        self.assertEqual(QUALITY_PROFILES["balanced"]["width"],832)

if __name__ == "__main__": unittest.main()
