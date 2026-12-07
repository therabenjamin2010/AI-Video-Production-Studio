import json
import tempfile
import unittest
from pathlib import Path
from quality.manual_review import record_manual_review


class ManualReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        build = self.root / "build"
        build.mkdir()
        (build / "shot_correction_plan.json").write_text(json.dumps({
            "corrections": [
                {"asset_id": "uncertain-1", "correction_route": {"action": "manual_review"}},
                {"asset_id": "image-1", "correction_route": {"action": "image_keyframe_regeneration_candidate"}}
            ]
        }))

    def tearDown(self):
        self.tmp.cleanup()

    def test_records_human_decision_without_automatic_action(self):
        result = record_manual_review(self.root, "build/shot_correction_plan.json",
            "uncertain-1", "Reviewer", "needs_more_evidence", "Need source frames")
        record = json.loads((self.root / result["review_file"]).read_text())
        self.assertEqual(record["decision"], "needs_more_evidence")
        self.assertFalse(record["automatic_generation_performed"])
        self.assertFalse(record["automatic_edit_performed"])

    def test_rejects_asset_not_routed_to_manual_review(self):
        with self.assertRaisesRegex(ValueError, "not routed"):
            record_manual_review(self.root, "build/shot_correction_plan.json",
                "image-1", "Reviewer", "dismiss")


if __name__ == "__main__":
    unittest.main()
