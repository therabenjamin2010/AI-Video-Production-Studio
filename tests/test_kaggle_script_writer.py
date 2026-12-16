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
        self.assertIn("Saved scene", self.source)
        self.assertNotIn("batch_size=2 if task=='episode' else 4", self.source)

    def test_fountain_heading_normalization_accepts_common_wrappers(self):
        self.assertIn("def heading_match(line):", self.source)
        self.assertIn("def normalize_fountain(text):", self.source)
        self.assertIn("candidate.upper()", self.source)
        self.assertIn("Write a complete scene", self.source)

    def test_duplicate_scene_is_not_silently_counted(self):
        self.assertIn("fallback_fountain_scene", self.source)
        self.assertIn("using safe fallback", self.source)

    def test_quality_report_checks_expected_scene_count_and_repetitions(self):
        self.assertIn("'expected_scene_count':total", self.source)
        self.assertIn("'fountain_scene_heading_count':len(heading_lines)", self.source)
        self.assertIn("'duplicate_long_paragraph_count'", self.source)
        self.assertIn("Scene count mismatch", self.source)
        self.assertIn("REVIEW_REQUIRED", self.source)

    def test_profile_validation_checks_required_fields_per_scene(self):
        self.assertIn("scene_blocks=[]", self.source)
        self.assertIn("Missing required fields within individual Cooking Shorts scenes", self.source)
        self.assertIn("Stickman scene contract failures", self.source)
        self.assertIn("VISUAL/ANIMATION PROMPT", self.source)
        self.assertIn("CAMERA/MOTION", self.source)

    def test_story_lock_and_editorial_gate_are_wired_into_generation(self):
        self.assertIn("deterministic_story_lock", self.source)
        self.assertNotIn("lock_prompt=", self.source)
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


class ScriptWriterReliabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "production"))
        import script_writer_reliability as reliability
        cls.reliability = reliability

    def test_deterministic_plan_always_has_exact_scene_count(self):
        lock = self.reliability.deterministic_story_lock(
            "Maya investigates her missing brother Daniel and uncovers a secret network.",
            "Maya is 27. Daniel was an investigative reporter.", "Thriller", 8)
        self.assertEqual(len(lock["scene_plan"]), 8)
        self.assertEqual(lock["characters"][0]["name"], "Maya")
        self.assertIn("Daniel", [x["name"] for x in lock["characters"]])

    def test_fallback_scene_is_valid_fountain_and_uses_locked_heading(self):
        lock = self.reliability.deterministic_story_lock("Maya investigates a mystery.", "", "Thriller", 8)
        scene = self.reliability.fallback_fountain_scene(lock["scene_plan"][0], lock)
        self.assertTrue(scene.startswith(lock["scene_plan"][0]["heading"]))
        self.assertGreater(len(scene.split()), 35)

    def test_checkpoint_saves_partial_script_and_report(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            lock = self.reliability.deterministic_story_lock("Maya investigates a mystery.", "", "Thriller", 8)
            self.reliability.save_script_checkpoint(directory, "episode", "INT. HOME - NIGHT\\nMaya enters.", lock,
                                                    [{"stage":"scene_1"}], "episode", 8, "simulated failure")
            self.assertTrue((Path(directory) / "episode.md").exists())
            report = json.loads((Path(directory) / "script_generation_report.json").read_text())
            self.assertEqual(report["status"], "partial")
            self.assertEqual(report["completed_scene_count"], 1)
