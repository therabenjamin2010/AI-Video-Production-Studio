import tempfile
import unittest
from pathlib import Path
from quality.visual_qc import build_visual_qc_report, inspect_image

class VisualQCTests(unittest.TestCase):
    def test_mock_outputs_are_not_claimed_as_inspected(self):
        report = build_visual_qc_report({"project_id":"p","results":[{"asset_id":"a","status":"simulated"}]})
        self.assertEqual(report["summary"]["inspected_count"], 0)
        self.assertFalse(report["summary"]["ready_for_human_review"])
        self.assertFalse(report["semantic_visual_analysis_performed"])

    def test_failed_generation_is_an_error(self):
        report = build_visual_qc_report({"results":[{"asset_id":"a","status":"failed"}]})
        self.assertEqual(report["summary"]["error_count"], 1)

    def test_missing_local_file_is_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = build_visual_qc_report({"results":[{"asset_id":"a","status":"success","output_uri":"missing.png"}]}, tmp)
        self.assertIn("file_missing", {x["code"] for x in report["assets"][0]["issues"]})

    def test_remote_file_is_not_claimed_as_inspected(self):
        report = build_visual_qc_report({"results":[{"asset_id":"a","status":"success","output_uri":"https://example.test/a.png"}]})
        self.assertEqual(report["assets"][0]["status"], "not_inspected")

    def test_unsupported_extension(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"file.txt"
            path.write_text("x")
            result=inspect_image(path)
        self.assertEqual(result["status"], "failed")
        self.assertIn("unsupported_format", {x["code"] for x in result["issues"]})

if __name__ == "__main__":
    unittest.main()
