import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.comfyui_validator import validate_comfyui_workflow


class ComfyUIWorkflowValidatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "build").mkdir()
        self.template = self.root / "build/video-workflow.json"
        self.template.write_text(json.dumps({
            "workflow": {
                "1": {"class_type": "VideoSampler", "inputs": {
                    "model_name": "video.safetensors", "prompt": "", "width": 512,
                    "height": 512, "frames": 8}},
                "2": {"class_type": "SaveVideo", "inputs": {"video": ["1", 0]}}
            },
            "bindings": {"prompt": "1.inputs.prompt", "width": "1.inputs.width",
                         "height": "1.inputs.height", "frames": "1.inputs.frames"}
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def object_info(self):
        return {
            "VideoSampler": {"input": {"required": {
                "model_name": [["video.safetensors"]], "prompt": ["STRING", {}],
                "width": ["INT", {"min": 64}], "height": ["INT", {"min": 64}],
                "frames": ["INT", {"min": 1}]} }},
            "SaveVideo": {"input": {"required": {"video": ["VIDEO", {}]}}}
        }

    def test_validates_installed_nodes_inputs_and_bindings(self):
        with patch("production.comfyui_validator._comfy_get",
                   return_value=(self.object_info(), "application/json")):
            report = validate_comfyui_workflow(self.root, "build/video-workflow.json")
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["node_count"], 2)
        self.assertEqual(report["model_checks"][0]["status"], "listed_by_comfyui")
        self.assertTrue(report["server_node_metadata_verified"])
        self.assertFalse(report["generation_verified"])
        self.assertFalse(report["runtime_verified"])

    def test_reports_missing_custom_node_and_missing_required_input(self):
        info = self.object_info()
        del info["SaveVideo"]
        data = json.loads(self.template.read_text())
        del data["workflow"]["1"]["inputs"]["frames"]
        self.template.write_text(json.dumps(data))
        with patch("production.comfyui_validator._comfy_get", return_value=(info, "application/json")):
            report = validate_comfyui_workflow(self.root, "build/video-workflow.json")
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["missing_nodes"][0]["class_type"], "SaveVideo")
        self.assertTrue(any("Missing required input" in x["issue"] for x in report["node_issues"]))

    def test_reports_invalid_binding_target(self):
        data = json.loads(self.template.read_text())
        data["bindings"]["prompt"] = "1.inputs.not_a_real_input"
        self.template.write_text(json.dumps(data))
        with patch("production.comfyui_validator._comfy_get", return_value=(self.object_info(), "application/json")):
            report = validate_comfyui_workflow(self.root, "build/video-workflow.json")
        self.assertEqual(report["status"], "failed")
        self.assertTrue(any(x["variable"] == "prompt" for x in report["binding_issues"]))

    def test_reports_workflow_link_to_missing_source_node(self):
        data = json.loads(self.template.read_text())
        data["workflow"]["2"]["inputs"]["video"] = ["missing-node", 0]
        self.template.write_text(json.dumps(data))
        with patch("production.comfyui_validator._comfy_get", return_value=(self.object_info(), "application/json")):
            report = validate_comfyui_workflow(self.root, "build/video-workflow.json")
        self.assertEqual(report["status"], "failed")
        self.assertTrue(any("missing source node" in item["issue"] for item in report["link_issues"]))

    def test_reports_workflow_link_to_unadvertised_output_index(self):
        data = json.loads(self.template.read_text())
        data["workflow"]["2"]["inputs"]["video"] = ["1", 1]
        self.template.write_text(json.dumps(data))
        info = self.object_info()
        info["VideoSampler"]["output"] = ["VIDEO"]
        with patch("production.comfyui_validator._comfy_get", return_value=(info, "application/json")):
            report = validate_comfyui_workflow(self.root, "build/video-workflow.json")
        self.assertEqual(report["status"], "failed")
        self.assertTrue(any("advertises 1 outputs" in item["issue"] for item in report["link_issues"]))

    def test_reports_model_selector_not_in_installed_choices_as_review(self):
        info = self.object_info()
        info["VideoSampler"]["input"]["required"]["model_name"] = [["other.safetensors"]]
        with patch("production.comfyui_validator._comfy_get", return_value=(info, "application/json")):
            report = validate_comfyui_workflow(self.root, "build/video-workflow.json")
        self.assertEqual(report["status"], "review")
        self.assertEqual(report["summary"]["model_choice_warning_count"], 1)

    def test_rejects_remote_server_and_path_escape(self):
        with self.assertRaisesRegex(ValueError, "localhost"):
            validate_comfyui_workflow(self.root, "build/video-workflow.json", "http://example.com:8188")
        with self.assertRaisesRegex(ValueError, "inside the project"):
            validate_comfyui_workflow(self.root, "../outside.json")


if __name__ == "__main__":
    unittest.main()
