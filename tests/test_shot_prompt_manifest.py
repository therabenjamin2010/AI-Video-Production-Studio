import unittest
from generation.shot_prompt_manifest import build_shot_prompt_manifest


class ShotPromptManifestTests(unittest.TestCase):
    def setUp(self):
        self.shots = [{"shot_id": "s1", "project_id": "film", "scene_id": "scene1",
            "order": 1, "duration_seconds": 4,
            "generation": {"image_prompt": "Mara in a workshop", "negative_prompt": "blur",
                           "aspect_ratio": "16:9", "seed": 42, "reference_asset_ids": ["mara"]},
            "camera": {"movement": "tracking"},
            "continuity": {"character_ids": ["mara"], "location_id": "workshop"}}]

    def test_exports_prompts_and_production_metadata(self):
        result = build_shot_prompt_manifest(self.shots, 1280, 720)
        self.assertEqual(result["shot_count"], 1)
        self.assertEqual(result["aspect_ratio"], "16:9")
        self.assertEqual(result["shots"][0]["seed"], 42)
        self.assertEqual(result["shots"][0]["camera"]["movement"], "tracking")
        self.assertFalse(result["generation_started"])

    def test_rejects_mixed_aspect_ratios(self):
        other = dict(self.shots[0])
        other["shot_id"] = "s2"
        other["generation"] = {**self.shots[0]["generation"], "aspect_ratio": "9:16"}
        with self.assertRaisesRegex(ValueError, "one aspect ratio"):
            build_shot_prompt_manifest(self.shots + [other])

    def test_rejects_missing_prompt_and_duplicate_ids(self):
        bad = dict(self.shots[0])
        bad["generation"] = {}
        with self.assertRaisesRegex(ValueError, "no image prompt"):
            build_shot_prompt_manifest([bad])
        with self.assertRaisesRegex(ValueError, "duplicate shot_id"):
            build_shot_prompt_manifest(self.shots + [self.shots[0]])


if __name__ == "__main__":
    unittest.main()
