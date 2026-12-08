import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.image_readiness import assess_image_readiness


class ImageReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.checkpoint = self.root / "ComfyUI/models/checkpoints/test.safetensors"
        self.checkpoint.parent.mkdir(parents=True)
        self.checkpoint.write_bytes(b"model")

    def tearDown(self):
        self.temp.cleanup()

    @patch("production.image_readiness._inventory_model")
    @patch("production.image_readiness.inspect_comfyui")
    def test_ready_when_server_and_exact_checkpoint_are_available(self, inspect, inventory):
        inventory.return_value = {"path": "ComfyUI/models/checkpoints/test.safetensors",
                                  "_resolved_path": self.checkpoint}
        inspect.return_value = {"status": "connected", "comfyui_version": "test",
            "checkpoint_loader_available": True, "installed_checkpoints": ["test.safetensors"],
            "devices": [{"name": "GPU"}]}
        result = assess_image_readiness(self.root, "ComfyUI/models/checkpoints/test.safetensors")
        self.assertEqual(result["status"], "ready_for_image_smoke_test")
        self.assertFalse(result["generation_started"])
        self.assertFalse(result["image_generated"])

    @patch("production.image_readiness._inventory_model")
    @patch("production.image_readiness.inspect_comfyui")
    def test_missing_checkpoint_is_blocked(self, inspect, inventory):
        inspect.return_value = {"status": "connected", "checkpoint_loader_available": True,
                                "installed_checkpoints": [], "devices": []}
        inventory.side_effect = ValueError("not in inventory")
        result = assess_image_readiness(self.root, "missing.safetensors")
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["checks"]["model"]["status"], "unavailable")

    @patch("production.image_readiness._inventory_model")
    @patch("production.image_readiness.inspect_comfyui")
    def test_unreachable_server_is_blocked_without_generation(self, inspect, inventory):
        inventory.return_value = {"path": "ComfyUI/models/checkpoints/test.safetensors",
                                  "_resolved_path": self.checkpoint}
        inspect.side_effect = RuntimeError("connection refused")
        result = assess_image_readiness(self.root, "ComfyUI/models/checkpoints/test.safetensors")
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["generation_started"])


if __name__ == "__main__":
    unittest.main()
