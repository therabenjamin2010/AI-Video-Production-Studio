import unittest

from storyboard.pipeline import screenplay_to_storyboard
from storyboard.screenplay_parser import parse_screenplay


SCREENPLAY = """Title: The Last Light

INT. OLD WORKSHOP - NIGHT

Mara pushes open the workshop door. Rainwater drips from her jacket.

MARA
(whispering)
Hello? Is somebody here?

She steps toward the workbench.

EXT. WORKSHOP YARD - DAWN

Mara emerges into the pale morning light.
"""


class ScreenplayParserTests(unittest.TestCase):
    def test_extracts_scenes_and_dialogue(self):
        script, scenes = parse_screenplay(
            SCREENPLAY, "sample-short-film", "screenplay-v1", "The Last Light"
        )
        self.assertEqual(len(scenes), 2)
        self.assertEqual(script["scene_ids"], ["scene-001", "scene-002"])
        self.assertEqual(scenes[0]["interior_exterior"], "INT")
        self.assertEqual(scenes[0]["time_of_day"], "night")
        self.assertEqual(scenes[0]["dialogue_blocks"][0]["character_id"], "mara")
        self.assertEqual(scenes[0]["dialogue_blocks"][0]["parenthetical"], "whispering")
        self.assertEqual(scenes[1]["interior_exterior"], "EXT")
        self.assertEqual(scenes[1]["time_of_day"], "dawn")

    def test_rejects_text_without_scene_headings(self):
        with self.assertRaises(ValueError):
            parse_screenplay("A story without sluglines.", "project-1", "script-1", "Title")

    def test_pipeline_generates_linked_shots_for_every_scene(self):
        result = screenplay_to_storyboard(
            SCREENPLAY, "sample-short-film", "screenplay-v1", "The Last Light",
            shots_per_scene=3,
        )
        self.assertEqual(len(result["scenes"]), 2)
        self.assertEqual(len(result["shots"]), 6)
        self.assertEqual(result["scenes"][0]["shot_ids"][0], result["shots"][0]["shot_id"])
        self.assertTrue(all(shot["generation"]["image_prompt"] for shot in result["shots"]))
        self.assertEqual(len(result["director_plan"]["shots"]), 6)
        self.assertFalse(result["director_plan"]["model_inference_performed"])
        self.assertIn("sound", result["shots"][0])


if __name__ == "__main__":
    unittest.main()
