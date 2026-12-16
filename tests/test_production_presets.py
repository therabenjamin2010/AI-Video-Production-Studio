import json
import unittest
from pathlib import Path

from production.workflow import build_workflow


ROOT = Path(__file__).resolve().parents[1]


class ProductionPresetTests(unittest.TestCase):
    def load_preset(self, name):
        path = ROOT / "examples" / "presets" / name
        return json.loads(path.read_text(encoding="utf-8"))

    def test_cooking_shorts_profile_is_vertical_and_ten_six_second_scenes(self):
        config = self.load_preset("cooking-shorts.json")
        self.assertEqual(config["aspect_ratio"], "9:16")
        self.assertEqual(config["default_scene_seconds"], 6)
        self.assertEqual(config["shots_per_scene"], 1)
        self.assertEqual(config["fps"], 30)
        self.assertEqual(config["backends"], {"image": "mock", "video": "mock", "tts": "mock"})
        workflow = build_workflow(config)
        self.assertEqual(workflow["aspect_ratio"]["label"], "Vertical (9:16)")
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        command = stages["storyboard"]["command"]
        self.assertIn("6", command)
        self.assertIn("--custom-style-description", command)

    def test_stickman_profile_is_landscape_and_ten_second_scenes(self):
        config = self.load_preset("stickman-explainer.json")
        self.assertEqual(config["aspect_ratio"], "16:9")
        self.assertEqual(config["default_scene_seconds"], 10)
        self.assertEqual(config["fps"], 24)
        self.assertEqual(config["backends"], {"image": "mock", "video": "mock", "tts": "mock"})
        workflow = build_workflow(config)
        self.assertEqual(workflow["aspect_ratio"]["label"], "Landscape (16:9)")
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        command = stages["storyboard"]["command"]
        self.assertIn("10", command)
        self.assertIn("Hand-inked stick-figure explainer animation", command[command.index("--custom-style-description") + 1])


if __name__ == "__main__":
    unittest.main()
