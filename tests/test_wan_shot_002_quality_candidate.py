import ast
import json
import unittest
from pathlib import Path


class WanShot002QualityCandidateTests(unittest.TestCase):
    def _source(self):
        path = Path("notebooks/kaggle_wan21_t4_shot_002_v2.ipynb")
        notebook = json.loads(path.read_text(encoding="utf-8"))
        cells = [cell for cell in notebook.get("cells", []) if cell.get("cell_type") == "code"]
        self.assertEqual(len(cells), 1)
        source = "".join(cells[0].get("source", []))
        ast.parse(source)
        return source

    def test_quality_candidate_uses_improved_settings(self):
        source = self._source()
        self.assertIn('graph["40"]["inputs"]["width"]=832', source)
        self.assertIn('graph["40"]["inputs"]["height"]=480', source)
        self.assertIn('graph["3"]["inputs"]["steps"]=20', source)
        self.assertIn('"frames":17', source)
        self.assertIn('"cfg":6', source)
        self.assertIn('"sampler":"uni_pc"', source)
        self.assertIn('"scheduler":"simple"', source)
        self.assertIn('"seed"]=424242', source)
        self.assertIn('ai-video-studio-wan21-t4-shot-002-v2', source)
        self.assertIn('Photorealistic documentary footage', source)

    def test_candidate_does_not_overwrite_or_delete_existing_comfyui(self):
        source = self._source()
        self.assertIn('COMFY=WORK/"ComfyUI_wan21_t4_shot_002_v2"', source)
        self.assertIn("comfy_created=False", source)
        self.assertRegex(source, r"if COMFY\\.exists\\(\\):\\s+raise RuntimeError")
        self.assertIn("comfy_created=True", source)
        self.assertIn("if comfy_created and COMFY.exists():", source)
        self.assertNotRegex(source, r"if COMFY\\.exists\\(\\):\\s+shutil\\.rmtree\\(COMFY\\)")

    def test_workflow_gates_old_and_candidate_kernels_before_submission(self):
        path = Path(".github/workflows/kaggle-wan21-t4-shot-002-quality-v2.yml")
        workflow = path.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("ai-video-studio-wan21-t4-shot-002", workflow)
        self.assertIn("ai-video-studio-wan21-t4-shot-002-v2", workflow)
        self.assertLess(workflow.index("Confirm old shot-002 kernel is terminal"),
                        workflow.index("Submit improved-quality Wan notebook"))
        self.assertLess(workflow.index("Check candidate kernel for an existing active run"),
                        workflow.index("Submit improved-quality Wan notebook"))
        self.assertIn("No new GPU job was submitted", workflow)
        self.assertIn("requested_generation_settings", workflow)
        self.assertIn("frames_decoded", workflow)
        self.assertIn("wan21-shot-002-quality-v2", workflow)
        self.assertNotIn("kaggle kernels stop", workflow)


if __name__ == "__main__":
    unittest.main()
