import tempfile
import unittest
from pathlib import Path

from production.script_writer import build_instruction, _validate_local_endpoint, save_script_output


class ScriptWriterTests(unittest.TestCase):
    def test_all_six_workflows_have_distinct_instructions(self):
        tasks = ("idea", "develop", "screenplay", "episode", "edit")
        prompts = [build_instruction(task, "A woman discovers a hidden city.") for task in tasks]
        self.assertEqual(len(set(prompts)), len(tasks))
        self.assertIn("5 distinct concepts", prompts[0])
        self.assertIn("story bible", prompts[1])
        self.assertIn("Write the screenplay", prompts[2])
        self.assertIn("one complete episode", prompts[3])
        self.assertIn("diagnosis", prompts[4])

    def test_local_endpoint_blocks_remote_hosts(self):
        self.assertEqual(_validate_local_endpoint("http://127.0.0.1:11434"), "http://127.0.0.1:11434")
        with self.assertRaises(ValueError):
            _validate_local_endpoint("https://example.com")

    def test_saves_human_edited_text_without_model_inference(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = {"content": "INT. ROOM - NIGHT\\n\\nA door opens.",
                      "status": "edited", "engine": "manual_edit", "task": "screenplay",
                      "model_inference_performed": False}
            saved = save_script_output(tmp, "demo-film", "screenplay", result)
            metadata = __import__("json").loads((Path(tmp) / saved["metadata_file"]).read_text())
            self.assertFalse(metadata["model_inference_performed"])
            self.assertEqual((Path(tmp) / saved["output_file"]).read_text().strip(), result["content"])

    def test_saves_generated_script_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = {"content": "INT. ROOM - NIGHT\n\nA door opens.", "status": "generated",
                      "engine": "ollama_local", "model": "qwen2.5:7b", "task": "screenplay",
                      "model_inference_performed": True}
            saved = save_script_output(tmp, "demo-film", "screenplay", result)
            self.assertTrue((Path(tmp) / saved["output_file"]).is_file())
            self.assertTrue((Path(tmp) / saved["metadata_file"]).is_file())

    def test_cooking_profile_enforces_exact_ugc_scene_structure(self):
        profile = {"script_id": "cooking-shorts-v1", "default_scene_seconds": 6, "fps": 30, "aspect_ratio": "9:16", "custom_style_description": "Authentic UGC smartphone kitchen footage."}
        prompt = build_instruction("screenplay", "A quick jollof rice recipe.", production_profile=profile)
        self.assertIn("exactly 10 numbered scenes", prompt)
        self.assertIn("exactly 6 seconds", prompt)
        self.assertIn("natural female voiceover", prompt)
        self.assertIn("sound effects", prompt)
        self.assertIn("smartphone camera", prompt)

    def test_stickman_profile_enforces_70_scenes_and_narration_length(self):
        profile = {"script_id": "stickman-explainer-v1", "default_scene_seconds": 10, "fps": 24, "aspect_ratio": "16:9", "custom_style_description": "Hand-inked stick figures."}
        prompt = build_instruction("screenplay", "Explain how memory works.", production_profile=profile)
        self.assertIn("exactly 70 numbered scenes", prompt)
        self.assertIn("22–25 spoken words", prompt)
        self.assertIn("11 minutes 40 seconds", prompt)

    def test_unknown_profile_is_rejected(self):
        profile = {"script_id": "untrusted", "default_scene_seconds": 5, "fps": 24, "aspect_ratio": "16:9"}
        with self.assertRaises(ValueError):
            build_instruction("screenplay", "A story.", production_profile=profile)


    def test_cooking_profile_output_validator_reports_scene_and_asset_gaps(self):
        from production.script_writer import validate_production_profile_output
        profile = {"script_id": "cooking-shorts-v1"}
        draft = "\\n".join(f"Scene {i}:\\nImage prompt: food\\nVideo prompt: movement\\nVoiceover: cook\\nSFX: sizzle\\nCamera movement: close-up\\nTransition: cut" for i in range(1, 11))
        report = validate_production_profile_output(draft, profile)
        self.assertTrue(report["passed"])
        self.assertEqual(report["detected_scene_count"], 10)
        report = validate_production_profile_output("Scene 1: only one scene", profile)
        self.assertFalse(report["passed"])
        self.assertTrue(report["warnings"])

    def test_stickman_profile_validator_checks_70_scenes_and_narration_word_count(self):
        from production.script_writer import validate_production_profile_output
        profile = {"script_id": "stickman-explainer-v1"}
        narration = " ".join(["The"] * 22)
        draft = "\\n".join(f"Scene {i}:\\nNarration: {narration}" for i in range(1, 71))
        self.assertTrue(validate_production_profile_output(draft, profile)["passed"])
        short = "\\n".join(f"Scene {i}:\\nNarration: too short" for i in range(1, 71))
        report = validate_production_profile_output(short, profile)
        self.assertFalse(report["passed"])
        self.assertTrue(any("22–25 words" in warning for warning in report["warnings"]))

if __name__ == "__main__":
    unittest.main()
