import ast
import json
import unittest
from pathlib import Path


class WanShot002NotebookConfigTests(unittest.TestCase):
    def test_quality_candidate_is_bounded_and_exports_review_frames(self):
        path = Path("notebooks/kaggle_wan21_t4_shot_002.ipynb")
        notebook = json.loads(path.read_text(encoding="utf-8"))
        source = "".join("".join(cell.get("source", []))
                           for cell in notebook.get("cells", [])
                           if cell.get("cell_type") == "code")
        ast.parse(source)
        self.assertIn('graph["3"]["inputs"]["steps"]=20', source)
        self.assertIn('"width":832,"height":480,"frames":17,"steps":20', source)
        self.assertIn("wan21_t4_shot_002_contact_sheet.jpg", source)
        self.assertIn("human_visual_review_required", source)
        self.assertIn("stream.width < 832 or stream.height < 480", source)
        self.assertIn("Photorealistic documentary footage", source)
        self.assertIn("cartoon, illustration, painting", source)


if __name__ == "__main__":
    unittest.main()
