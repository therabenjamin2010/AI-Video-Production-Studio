import unittest
from production.visual_styles import STYLE_PRESETS, apply_style_to_reference_plan, apply_visual_style, build_visual_style

class VisualStyleTests(unittest.TestCase):
    def setUp(self):
        self.shots = [{"shot_id":"s1","scene_id":"scene-1","generation":{"image_prompt":"A person enters.","video_prompt":"Animate the person entering.","negative_prompt":"blur"}}]

    def test_all_presets_are_available(self):
        self.assertIn("balanced_hybrid", STYLE_PRESETS)
        self.assertIn("cinematic_photoreal", STYLE_PRESETS)
        self.assertGreaterEqual(len(STYLE_PRESETS), 9)

    def test_default_hybrid_applies_to_both_prompts(self):
        style = build_visual_style()
        shot = apply_visual_style(self.shots, style)[0]
        self.assertIn("Balanced hybrid", shot["generation"]["visual_style_label"])
        self.assertIn("realistic cinematic footage", shot["generation"]["image_prompt"])
        self.assertIn("realistic cinematic footage", shot["generation"]["video_prompt"])
        self.assertIn("blur", shot["generation"]["negative_prompt"])

    def test_custom_style_requires_description(self):
        with self.assertRaises(ValueError):
            build_visual_style("custom")
        style = build_visual_style("custom", custom_description="Paper cutout miniature world")
        self.assertIn("Paper cutout", style["description"])

    def test_scene_override_changes_only_selected_scene(self):
        style = build_visual_style("cinematic_photoreal", scene_overrides={"scene-1":"stylized_3d"})
        shot = apply_visual_style(self.shots, style)[0]
        self.assertEqual(shot["generation"]["visual_style_id"], "stylized_3d")
        self.assertIn("stylized 3D", shot["generation"]["image_prompt"])

    def test_strength_and_hybrid_components_validation(self):
        with self.assertRaises(ValueError):
            build_visual_style(strength=1.1)
        with self.assertRaises(ValueError):
            build_visual_style(hybrid_components=["not-a-style"])

    def test_style_is_applied_to_reference_sheet_prompts(self):
        refs = {"assets":[{"prompt":"Character model sheet","negative_prompt":"watermark"}]}
        styled = apply_style_to_reference_plan(refs, build_visual_style("anime"))
        self.assertIn("anime visual language", styled["assets"][0]["prompt"])
        self.assertEqual(styled["assets"][0]["visual_style_id"], "anime")
        self.assertIn("photographic live-action", styled["assets"][0]["negative_prompt"])

    def test_hybrid_components_are_included_in_style_brief(self):
        style = build_visual_style("cinematic_photoreal", hybrid_components=["motion_graphics"])
        self.assertIn("motion-graphics aesthetic", style["description"])

    def test_does_not_mutate_input(self):
        original = self.shots[0]["generation"]["image_prompt"]
        apply_visual_style(self.shots, build_visual_style())
        self.assertEqual(self.shots[0]["generation"]["image_prompt"], original)

if __name__ == "__main__":
    unittest.main()
