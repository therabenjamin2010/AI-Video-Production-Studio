import ast
import json
import unittest
from pathlib import Path


class WanTwoShotNotebookTests(unittest.TestCase):
    def test_notebook_runs_two_independent_prompts_and_assembles_without_looping(self):
        path = Path("notebooks/kaggle_wan21_t4_two_shot_film.ipynb")
        notebook = json.loads(path.read_text(encoding="utf-8"))
        source = "\n".join(
            "".join(cell.get("source", []))
            for cell in notebook.get("cells", [])
            if cell.get("cell_type") == "code"
        )
        ast.parse(source)
        self.assertIn('("shot-001",424242,', source)
        self.assertIn('("shot-002",424243,', source)
        self.assertIn('for shot_id,seed,prompt_text in shot_specs:', source)
        self.assertIn('len(set(hashes))!=2', source)
        self.assertIn('concat=n=2:v=1:a=0[outv]', source)
        self.assertIn('"source_looping":False', source)
        self.assertIn('human_visual_review_required', source)
        self.assertIn('same_subject_identity_guaranteed', source)
        self.assertIn('wan21_two_shot_master.mp4', source)


if __name__ == "__main__":
    unittest.main()
