import json
import tempfile
import unittest
import importlib.util
from pathlib import Path

if importlib.util.find_spec("PIL") is not None:
    from PIL import Image
else:
    Image = None
from quality.technical_file_repair import (
    prepare_technical_image_repair, execute_technical_image_repair,
)


@unittest.skipUnless(Image is not None, "Pillow is an optional local image-repair dependency")
class TechnicalFileRepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        Image.new("RGB", (12, 8), "white").save(self.root / "source.png")

    def tearDown(self):
        self.tmp.cleanup()

    def test_repair_requires_approval_and_preserves_source(self):
        approved = prepare_technical_image_repair(
            self.root, "source.png", "repaired/fixed.png", "Reviewer", "repair-1")
        self.assertTrue((self.root / "source.png").is_file())
        result = execute_technical_image_repair(self.root, approved["approval_file"])
        self.assertEqual(result["dimensions"], [12, 8])
        self.assertTrue((self.root / "source.png").is_file())
        self.assertTrue((self.root / "repaired/fixed.png").is_file())
        record = json.loads((self.root / approved["approval_file"]).read_text())
        self.assertEqual(record["execution_status"], "completed_pending_review")

    def test_source_change_invalidates_approval(self):
        approved = prepare_technical_image_repair(
            self.root, "source.png", "fixed.png", "Reviewer", "repair-2")
        Image.new("RGB", (2, 2), "black").save(self.root / "source.png")
        with self.assertRaisesRegex(ValueError, "source changed"):
            execute_technical_image_repair(self.root, approved["approval_file"])

    def test_rejects_overwrite_and_path_traversal(self):
        with self.assertRaises(ValueError):
            prepare_technical_image_repair(self.root, "source.png", "source.png", "Reviewer", "repair-3")
        with self.assertRaises(ValueError):
            prepare_technical_image_repair(self.root, "../source.png", "fixed.png", "Reviewer", "repair-4")


if __name__ == "__main__":
    unittest.main()
