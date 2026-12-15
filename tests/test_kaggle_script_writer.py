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
        source = self.source.replace("__STUDIO_REQUEST_JSON__", '{"task":"screenplay","brief":"A story"}')
        ast.parse(source)

    def test_screenplay_and_episode_use_outline_and_continuity_batches(self):
        self.assertIn("scene-by-scene outline", self.source)
        self.assertIn("for start in range(1,total+1,4)", self.source)
        self.assertIn("ESTABLISHED CONTINUITY", self.source)
        self.assertIn("continuity_", self.source)

    def test_planning_outline_is_saved_separately_from_importable_screenplay(self):
        self.assertIn("outline_text=outline", self.source)
        self.assertIn('content="\\\\n\\\\n".join(chunks)', self.source)
        self.assertIn("stem+'-outline.md'", self.source)
        self.assertNotIn("# Scene outline (planning reference)", self.source)

    def test_quality_report_contains_structural_checks(self):
        self.assertIn("fountain_scene_heading_count", self.source)
        self.assertIn("human_review_required", self.source)
        self.assertIn("quality_checks", self.source)


if __name__ == "__main__":
    unittest.main()
