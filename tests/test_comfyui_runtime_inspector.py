import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.inspect_comfyui_runtime import run


class ComfyUIRuntimeInspectorTests(unittest.TestCase):
    def test_success_writes_read_only_runtime_report(self):
        inspection = {
            "status": "connected",
            "devices": [{"name": "Test GPU", "vram_total": 1000}],
            "reference_conditioning": {
                "wan22_i2v": {"status": "single_start_image_only"},
                "ipadapter": {"status": "candidate_files_detected_compatibility_unverified"},
            },
        }
        with tempfile.TemporaryDirectory() as folder:
            with patch("production.inspect_comfyui_runtime.inspect_comfyui", return_value=inspection):
                result = run("http://127.0.0.1:8188", "build/runtime/report.json", folder)
            path = Path(folder) / "build/runtime/report.json"
            saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "inspection_completed")
        self.assertEqual(saved["inspection"], inspection)
        self.assertEqual(saved["report_path"], "build/runtime/report.json")
        self.assertFalse(saved["generation_started"])
        self.assertFalse(saved["workflow_submitted"])
        self.assertFalse(saved["weights_downloaded"])
        self.assertFalse(saved["nodes_installed"])

    def test_unavailable_runtime_writes_failure_report(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("production.inspect_comfyui_runtime.inspect_comfyui",
                       side_effect=RuntimeError("connection refused")):
                result = run("http://127.0.0.1:8188", "report.json", folder)
            saved = json.loads((Path(folder) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "inspection_failed")
        self.assertEqual(saved["error"], "connection refused")
        self.assertFalse(saved["generation_started"])

    def test_rejects_absolute_or_escaping_report_path(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                run("http://127.0.0.1:8188", "/tmp/report.json", folder)
            with self.assertRaises(ValueError):
                run("http://127.0.0.1:8188", "../report.json", folder)

    def test_runtime_failure_does_not_claim_inspection(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("production.inspect_comfyui_runtime.inspect_comfyui",
                       side_effect=ValueError("non-loopback endpoint")):
                result = run("http://example.com:8188", "report.json", folder)
        self.assertEqual(result["status"], "inspection_failed")
        self.assertNotIn("inspection", result)


if __name__ == "__main__":
    unittest.main()
