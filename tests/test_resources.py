import tempfile
import unittest
from pathlib import Path

from production.resources import (
    load_resource_config, save_resource_config, scan_resources, run_resource_scan,
)


class ResourceInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "ComfyUI/models/checkpoints").mkdir(parents=True)
        (self.root / "ComfyUI/models/loras").mkdir(parents=True)
        (self.root / "ComfyUI/models/video_models").mkdir(parents=True)
        (self.root / "voices").mkdir()
        (self.root / "ComfyUI/models/checkpoints/film-model.safetensors").write_bytes(b"weights")
        (self.root / "ComfyUI/models/loras/style.safetensors").write_bytes(b"lora")
        (self.root / "ComfyUI/models/video_models/video-model.safetensors").write_bytes(b"video")
        (self.root / "voices/en_US-lessac-medium.onnx").write_bytes(b"voice")
        (self.root / "notes.txt").write_text("not a model")

    def tearDown(self):
        self.temp.cleanup()

    def test_scan_classifies_models_and_reports_hardware(self):
        report = scan_resources(self.root, ["ComfyUI/models", "voices", "missing"])
        self.assertEqual(report["summary"]["model_file_count"], 4)
        kinds = {item["name"]: item["kind"] for item in report["models"]}
        self.assertEqual(kinds["film-model.safetensors"], "image_checkpoint")
        self.assertEqual(kinds["style.safetensors"], "lora")
        self.assertEqual(kinds["video-model.safetensors"], "video_model")
        self.assertEqual(kinds["en_US-lessac-medium.onnx"], "piper_voice")
        self.assertIn("logical_cpu_count", report["hardware"])
        self.assertIn("gpu", report["hardware"])
        self.assertEqual(report["missing_directories"], ["missing"])
        self.assertTrue(all(item["runtime_verified"] is False for item in report["models"]))
        video_assessment = next(a for a in report["compatibility"]["assessments"] if a["model_name"] == "video-model.safetensors")
        self.assertEqual(video_assessment["engine"], "comfyui_video")
        self.assertEqual(video_assessment["status"], "manual_verification_required")

    def test_compatibility_advisor_flags_missing_piper_config(self):
        report = scan_resources(self.root, ["voices"])
        assessment = report["compatibility"]["assessments"][0]
        self.assertEqual(assessment["status"], "missing_companion_config")
        self.assertEqual(assessment["engine"], "piper_tts")
        self.assertFalse(assessment["runtime_verified"])
        self.assertEqual(assessment["hardware_fit"], "unknown")

    def test_piper_candidate_requires_both_config_and_runtime(self):
        voice = self.root / "voices/en_US-lessac-medium.onnx"
        Path(str(voice) + ".json").write_text("{}", encoding="utf-8")
        from unittest.mock import patch
        with patch("production.resources._runtime_capabilities", return_value={
            "executables": {"comfyui_command": None, "piper": "/usr/bin/piper"},
            "python_packages": {"torch": False, "onnxruntime": False,
                                "diffusers": False, "transformers": False, "cv2": False},
        }):
            report = scan_resources(self.root, ["voices"])
        self.assertEqual(report["compatibility"]["assessments"][0]["status"],
                         "candidate_ready_for_smoke_test")

    def test_config_can_be_saved_and_reloaded(self):
        initial = load_resource_config(self.root)
        self.assertFalse(initial["saved"])
        saved = save_resource_config(self.root, {"directories": ["ComfyUI/models", "voices"]})
        self.assertTrue(saved["saved"])
        loaded = load_resource_config(self.root)
        self.assertTrue(loaded["saved"])
        self.assertEqual(loaded["config"]["directories"], ["ComfyUI/models", "voices"])

    def test_relative_path_traversal_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "escapes"):
            save_resource_config(self.root, {"directories": ["../outside"]})

    def test_scan_report_is_persisted(self):
        save_resource_config(self.root, {"directories": ["ComfyUI/models"]})
        report = run_resource_scan(self.root)
        self.assertTrue((self.root / "build/resource-inventory.json").is_file())
        self.assertEqual(report["summary"]["model_file_count"], 3)


if __name__ == "__main__":
    unittest.main()
