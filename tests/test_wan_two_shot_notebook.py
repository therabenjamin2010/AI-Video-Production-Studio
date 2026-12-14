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




    def test_notebook_refuses_to_overwrite_or_delete_preexisting_comfyui_files(self):
        path = Path("notebooks/kaggle_wan21_t4_two_shot_film.ipynb")
        notebook = json.loads(path.read_text(encoding="utf-8"))
        source = "\\n".join(
            "".join(cell.get("source", []))
            for cell in notebook.get("cells", [])
            if cell.get("cell_type") == "code"
        )
        self.assertIn('COMFY=WORK/"ComfyUI_wan21_two_shot_candidate"', source)
        self.assertRegex(source, r"if COMFY\\.exists\\(\\):\\s+raise RuntimeError")
        self.assertIn("comfy_created=True", source)
        self.assertIn("if comfy_created and COMFY.exists():", source)
        self.assertNotRegex(source, r"if COMFY\\.exists\\(\\):\\s+shutil\\.rmtree\\(COMFY\\)")

    def test_workflow_blocks_new_gpu_submission_until_old_kernel_is_terminal(self):
        workflow = Path(".github/workflows/kaggle-wan21-t4-two-shot-film.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("ai-video-studio-wan21-t4-shot-002", workflow)
        self.assertIn("KernelWorkerStatus[.](QUEUED|RUNNING|INITIALIZED)", workflow)
        self.assertIn("No new GPU job was submitted", workflow)
        self.assertLess(workflow.index("Check previous shot-002 job is terminal"),
                        workflow.index("Submit the two-shot notebook"))
        self.assertIn("wan21-two-shot-film-candidate", workflow)

if __name__ == "__main__":
    unittest.main()
