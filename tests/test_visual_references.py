import unittest

from visuals.references import build_visual_reference_plan


class VisualReferenceTests(unittest.TestCase):
    def setUp(self):
        self.characters = [{"character_id": "mara", "display_name": "Mara", "visual_identity": {"face": "oval face", "hair": "short black curls", "wardrobe_baseline": "blue coat", "locked_attributes": ["scar over left eyebrow"], "reference_asset_ids": []}}]
        self.environments = [{"location_id": "workshop", "display_name": "Workshop", "environment_identity": {"interior_exterior": "INT", "architecture": "brick industrial room", "layout": "bench at north wall", "reference_asset_ids": []}}]
        self.shots = [{"shot_id": "s1", "continuity": {"character_ids": ["mara"], "location_id": "workshop"}, "generation": {"reference_asset_ids": []}}]

    def test_creates_stable_references_and_links_shots(self):
        result = build_visual_reference_plan(self.characters, self.environments, self.shots, "film-01")
        self.assertEqual(result["character_reference_ids"]["mara"], "ref-character-mara")
        self.assertEqual(result["environment_reference_ids"]["workshop"], "ref-environment-workshop")
        self.assertEqual(set(self.shots[0]["generation"]["reference_asset_ids"]), {"ref-character-mara", "ref-environment-workshop"})
        self.assertIn("short black curls", result["assets"][0]["prompt"])
        self.assertEqual(result["generation_status"], "planned_only")

    def test_optional_explicit_prop_reference(self):
        result = build_visual_reference_plan([], [], [], "film-01", props=[{"prop_id": "brass-key", "display_name": "Brass Key", "description": "worn brass key"}])
        self.assertEqual(result["prop_reference_ids"]["brass-key"], "ref-prop-brass-key")

    def test_rejects_empty_project_id(self):
        with self.assertRaises(ValueError):
            build_visual_reference_plan([], [], [], " ")


if __name__ == "__main__":
    unittest.main()
