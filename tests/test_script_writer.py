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


if __name__ == "__main__":
    unittest.main()
