import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.comfyui_model_matcher import match_workflow_models


class ComfyUIModelMatcherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "build").mkdir()
        (self.root / "build/resource-inventory.json").write_text(json.dumps({
            "models": [{"name": "wan.safetensors", "path": "ComfyUI/models/video/wan.safetensors",
                        "kind": "video_model", "size_bytes": 1234}]
        }))
        (self.root / "build/workflow.json").write_text(json.dumps({
            "model_family": "wan",
            "workflow": {"1": {"class_type": "LoadVideoModel",
                               "inputs": {"model_name": "wan.safetensors"}}}
        }))
        self.info = {"LoadVideoModel": {"input": {"required": {
            "model_name": [["wan.safetensors", "other.safetensors"]]
        }}}}

    def tearDown(self):
        self.temp.cleanup()

    @patch("production.comfyui_model_matcher._comfy_get")
    def test_exact_inventory_and_node_choice_match(self, get):
        get.return_value = (self.info, {})
        result = match_workflow_models(self.root, "build/workflow.json")
        self.assertEqual(result["status"], "compatible")
        self.assertEqual(result["selectors"][0]["status"], "compatible")
        self.assertFalse(result["runtime_verified"])

    @patch("production.comfyui_model_matcher._comfy_get")
    def test_missing_model_choice_is_reported(self, get):
        get.return_value = ({"LoadVideoModel": {"input": {"required": {
            "model_name": [["other.safetensors"]]
        }}}}, {})
        result = match_workflow_models(self.root, "build/workflow.json")
        self.assertEqual(result["status"], "missing_model")

    @patch("production.comfyui_model_matcher._comfy_get")
    def test_inventory_absence_requires_review(self, get):
        (self.root / "build/resource-inventory.json").write_text(json.dumps({"models": []}))
        get.return_value = (self.info, {})
        result = match_workflow_models(self.root, "build/workflow.json")
        self.assertEqual(result["status"], "needs_review")
        self.assertEqual(result["selectors"][0]["inventory_matches"], [])

    @patch("production.comfyui_model_matcher._comfy_get")
    def test_missing_custom_node_is_reported(self, get):
        get.return_value = ({}, {})
        result = match_workflow_models(self.root, "build/workflow.json")
        self.assertEqual(result["status"], "missing_nodes")
        self.assertEqual(result["missing_nodes"][0]["class_type"], "LoadVideoModel")

    def test_rejects_path_escape(self):
        with self.assertRaises(ValueError):
            match_workflow_models(self.root, "../outside.json")


if __name__ == "__main__":
    unittest.main()
