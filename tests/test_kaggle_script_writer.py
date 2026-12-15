import ast
import json
import unittest
from pathlib import Path


class KaggleScriptWriterNotebookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = Path(__file__).resolve().parents[1] / "notebooks" / "kaggle_script_writer.ipynb"
        cls.notebook = json.loads(cls.path.read_text(encoding="utf-8"))
        cls.source = "".join(cls.notebook["cells"][1]["source"])

    def test_notebook_is_valid_and_has_request_placeholder(self):
        self.assertEqual(self.notebook["nbformat"], 4)
        self.assertIn("__STUDIO_REQUEST_JSON__", self.source)

    def test_python_cell_parses_after_workflow_request_injection(self):
        source = self.source.replace("__STUDIO_REQUEST_JSON__", '{"task":"episode","brief":"A story"}')
        ast.parse(source)

    def test_episode_and_screenplay_are_generated_one_scene_at_a_time(self):
        self.assertIn("for scene_no in range(1,total+1)", self.source)
        self.assertIn("Write ONLY scene {scene_no} of {total}", self.source)
        self.assertIn("Generated and validated scene", self.source)
        self.assertNotIn("batch_size=2 if task=='episode' else 4", self.source)

    def test_fountain_heading_normalization_accepts_common_wrappers(self):
        self.assertIn("def heading_match(line):", self.source)
        self.assertIn("def normalize_fountain(text):", self.source)
        self.assertIn("candidate.upper()", self.source)
        self.assertIn("FORMAT CORRECTION", self.source)

    def test_duplicate_scene_is_not_silently_counted(self):
        self.assertIn("seen_scene_text=set()", self.source)
        self.assertIn("Model repeated scene", self.source)
        self.assertIn("Repeated scene headings detected", self.source)

    def test_quality_report_checks_expected_scene_count_and_repetitions(self):
        self.assertIn("'expected_scene_count':total", self.source)
        self.assertIn("'fountain_scene_heading_count':len(heading_lines)", self.source)
        self.assertIn("'duplicate_long_paragraph_count'", self.source)
        self.assertIn("Scene count mismatch", self.source)
        self.assertIn("REVIEW_REQUIRED", self.source)

    def test_story_lock_and_editorial_gate_are_wired_into_generation(self):
        self.assertIn("lock_prompt=", self.source)
        self.assertIn("validate_story_lock(lock,total)", self.source)
        self.assertIn("LOCKED SCENE CONTRACT", self.source)
        self.assertIn("canonical character names", self.source)
        self.assertIn("editorial_review", self.source)
        self.assertIn("editorial_gate(editorial)", self.source)
        self.assertIn("'production_eligible':bool", self.source)

    def test_outline_is_saved_separately_from_screenplay(self):
        self.assertIn("outline_text=json.dumps(lock", self.source)
        self.assertIn("stem+'-outline.md'", self.source)
        self.assertIn("(OUT/(stem+'.md')).write_text(content", self.source)


if __name__ == "__main__":
    unittest.main()
