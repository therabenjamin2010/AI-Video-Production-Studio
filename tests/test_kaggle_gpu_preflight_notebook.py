import json
import unittest
from pathlib import Path


class KaggleGpuPreflightNotebookTests(unittest.TestCase):
    def test_notebook_is_valid_and_diagnostic_only(self):
        path = Path(__file__).resolve().parents[1] / "notebooks" / "kaggle_gpu_preflight.ipynb"
        notebook = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(notebook.get("nbformat"), 4)
        self.assertGreaterEqual(len(notebook.get("cells", [])), 3)

        code = "\n".join(
            "".join(cell.get("source", []))
            for cell in notebook["cells"]
            if cell.get("cell_type") == "code"
        )
        self.assertIn("torch.cuda.is_available()", code)
        self.assertIn("nvidia-smi", code)
        self.assertIn("total_memory", code)

        lowered = code.lower()
        forbidden = (
            "from_pretrained(",
            "torch.hub.load(",
            "ngrok",
            "http.server",
            "subprocess.popen",
            "wget ",
            "curl ",
        )
        for marker in forbidden:
            self.assertNotIn(marker, lowered)


if __name__ == "__main__":
    unittest.main()
