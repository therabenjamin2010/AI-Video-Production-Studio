import json
import tempfile
import unittest
from pathlib import Path

from production.hardware_workflow_advisor import recommend_workflow_settings


class HardwareWorkflowAdvisorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "build").mkdir()
        (self.root / "build/workflow.json").write_text(json.dumps({
            "model_family": "wan", "model_name": "Wan example",
            "profile": {"width": 1280, "height": 720, "fps": 24, "duration_seconds": 5},
            "workflow": {"1": {"class_type": "VideoModel", "inputs": {}}}
        }))

    def tearDown(self):
        self.temp.cleanup()

    def save_inventory(self, ram=32, vram=12, detected=True):
        (self.root / "build/resource-inventory.json").write_text(json.dumps({
            "hardware": {"system_memory_gb": ram,
                         "gpu": {"detected": detected, "detection": "nvidia-smi",
                                 "devices": ([{"name": "Test GPU", "vram_gb": vram}] if detected else [])}}
        }))

    def test_uses_gpu_tier_and_scales_large_template_preserving_aspect(self):
        self.save_inventory(ram=32, vram=12)
        result = recommend_workflow_settings(self.root, "build/workflow.json")
        profile = result["recommended_profile"]
        self.assertEqual(result["status"], "measured_gpu_heuristic")
        self.assertLessEqual(profile["width"] * profile["height"], 640 * 360)
        self.assertAlmostEqual(profile["width"] / profile["height"], 16 / 9, delta=0.03)
        self.assertEqual(profile["fps"], 12)
        self.assertFalse(result["workflow_modified"])

    def test_unknown_gpu_uses_conservative_profile(self):
        self.save_inventory(ram=16, detected=False)
        result = recommend_workflow_settings(self.root, "build/workflow.json")
        self.assertEqual(result["status"], "conservative_unknown_gpu")
        self.assertIn("No usable NVIDIA VRAM", " ".join(result["notes"]))

    def test_low_ram_reduces_profile_and_flags_high_risk(self):
        self.save_inventory(ram=7, vram=16)
        result = recommend_workflow_settings(self.root, "build/workflow.json")
        self.assertEqual(result["status"], "high_memory_risk")
        self.assertLessEqual(result["recommended_profile"]["fps"], 8)
        self.assertLessEqual(result["recommended_profile"]["duration_seconds"], 1)

    def test_retains_existing_small_dimensions(self):
        data = json.loads((self.root / "build/workflow.json").read_text())
        data["profile"].update({"width": 384, "height": 216})
        (self.root / "build/workflow.json").write_text(json.dumps(data))
        self.save_inventory(ram=32, vram=24)
        result = recommend_workflow_settings(self.root, "build/workflow.json")
        self.assertEqual(result["recommended_profile"]["width"], 384)
        self.assertEqual(result["recommended_profile"]["height"], 216)

    def test_requires_saved_inventory(self):
        with self.assertRaises(ValueError):
            recommend_workflow_settings(self.root, "build/workflow.json")

    def test_rejects_path_escape(self):
        self.save_inventory()
        with self.assertRaises(ValueError):
            recommend_workflow_settings(self.root, "../outside.json")


if __name__ == "__main__":
    unittest.main()
