"""Focused tests for the opt-in VACE + Depth Anything 3 workflow."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from generation.video import VideoGenerationRequest, build_bound_workflow, validate_vace_video_template
from generation.vace_preflight import inspect_vace_runtime


ROOT = Path(__file__).resolve().parents[1]


class VaceDepthWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.template = json.loads((ROOT / "workflows/wan2.1_vace_1.3b_depth_control_api.json").read_text())

    def test_depth_workflow_routes_frame_sequence_through_da3_into_vace(self):
        validate_vace_video_template(self.template)
        request = VideoGenerationRequest(
            "depth-job", "project", "scene", "shot", "test prompt",
            duration_seconds=1.0, control_video_filename="blender-camera.mp4", control_video_mode="depth",
        )
        bound = build_bound_workflow(self.template, request)
        self.assertEqual(bound["10"]["inputs"]["file"], "blender-camera.mp4")
        self.assertEqual(bound["24"]["inputs"]["image"], ["11", 0])
        self.assertEqual(bound["25"]["inputs"]["da3_geometry"], ["24", 0])
        self.assertEqual(bound["18"]["inputs"]["control_video"], ["25", 0])
        self.assertEqual(bound["24"]["inputs"]["mode"], "mono")
        self.assertEqual(bound["25"]["inputs"]["output"], "depth")
        self.assertEqual(bound["25"]["inputs"]["output.normalization"], "v2_style")
        self.assertIs(bound["25"]["inputs"]["output.apply_sky_clip"], False)


    def test_depth_api_graph_links_and_studio_bindings_are_complete(self):
        workflow = self.template["workflow"]
        for node_id, node in workflow.items():
            self.assertIsInstance(node.get("class_type"), str)
            self.assertIsInstance(node.get("inputs"), dict)
            for input_name, value in node["inputs"].items():
                if (isinstance(value, list) and len(value) == 2
                        and isinstance(value[0], str) and value[0].isdigit()
                        and isinstance(value[1], int)):
                    self.assertIn(value[0], workflow,
                                  f"node {node_id}.{input_name} references missing node {value[0]}")
        for variable, path in self.template["bindings"].items():
            parts = path.split(".")
            self.assertEqual(len(parts), 3, f"invalid binding for {variable}")
            node_id, section, input_name = parts
            self.assertEqual(section, "inputs")
            self.assertIn(node_id, workflow)
            self.assertIn(input_name, workflow[node_id]["inputs"])
        self.assertEqual(self.template["video_control"]["preprocessing_chain"], [
            {"node_id": "24", "node_class": "DA3Inference", "input": "image", "output_index": 0},
            {"node_id": "25", "node_class": "DA3Render", "input": "da3_geometry", "output_index": 0},
        ])
        self.assertEqual(workflow["24"]["inputs"]["image"], ["11", 0])
        self.assertEqual(workflow["25"]["inputs"]["da3_geometry"], ["24", 0])
        self.assertEqual(workflow["18"]["inputs"]["control_video"], ["25", 0])
        self.assertEqual(workflow["24"]["inputs"]["mode"], "mono")
        self.assertEqual(workflow["25"]["inputs"]["output"], "depth")
        self.assertEqual(workflow["25"]["inputs"]["output.normalization"], "v2_style")
        self.assertIs(workflow["25"]["inputs"]["output.apply_sky_clip"], False)

    def test_depth_chain_rejects_disconnected_da3_stage(self):
        broken = json.loads(json.dumps(self.template))
        broken["workflow"]["25"]["inputs"]["da3_geometry"] = ["11", 0]
        with self.assertRaisesRegex(ValueError, "not connected"):
            validate_vace_video_template(broken)

    def test_preflight_requires_da3_nodes_and_checkpoint_only_for_depth_template(self):
        names = {node["class_type"] for node in self.template["workflow"].values()}
        info = {name: {"input": {"required": {}, "optional": {}, "hidden": {}}} for name in names}
        for node in self.template["workflow"].values():
            info[node["class_type"]]["input"]["required"].update(node["inputs"])
        responses = {
            "/system_stats": {"devices": [{"name": "Mock GPU", "vram_free": 8_000_000_000}]},
            "/object_info": info,
            "/models/diffusion_models": ["wan2.1_vace_1.3B_fp16.safetensors"],
            "/models/text_encoders": ["umt5_xxl_fp8_e4m3fn_scaled.safetensors"],
            "/models/vae": ["wan_2.1_vae.safetensors"],
            "/models/geometry_estimation": ["depth_anything_3_small.safetensors"],
        }
        with patch("generation.vace_preflight._get_json",
                   side_effect=lambda server, path, timeout: responses[path]):
            report = inspect_vace_runtime("http://comfy.test", self.template)
        self.assertTrue(report["ready_for_generation"])
        self.assertTrue(report["checks"]["models"]["details"]["geometry_estimation"]["available"])
        self.assertIn("DA3Inference", report["checks"]["nodes"]["required"])

    def test_preflight_flags_required_inputs_missing_from_template(self):
        names = {node["class_type"] for node in self.template["workflow"].values()}
        info = {name: {"input": {"required": {}, "optional": {}, "hidden": {}}} for name in names}
        for node in self.template["workflow"].values():
            info[node["class_type"]]["input"]["required"].update(node["inputs"])
        info["CLIPTextEncode"]["input"]["required"]["required_by_runtime"] = ["STRING", {}]
        responses = {
            "/system_stats": {"devices": [{"name": "Mock GPU"}]},
            "/object_info": info,
            "/models/diffusion_models": ["wan2.1_vace_1.3B_fp16.safetensors"],
            "/models/text_encoders": ["umt5_xxl_fp8_e4m3fn_scaled.safetensors"],
            "/models/vae": ["wan_2.1_vae.safetensors"],
            "/models/geometry_estimation": ["depth_anything_3_small.safetensors"],
        }
        with patch("generation.vace_preflight._get_json",
                   side_effect=lambda server, path, timeout: responses[path]):
            report = inspect_vace_runtime("http://comfy.test", self.template)
        self.assertFalse(report["checks"]["nodes"]["ok"])
        self.assertIn(
            "required_by_runtime",
            report["checks"]["nodes"]["details"]["CLIPTextEncode"]["missing_required_inputs"],
        )
        self.assertFalse(report["ready_for_generation"])


    def test_preflight_accepts_selected_dynamic_combo_child_inputs(self):
        input_spec = {
            "required": {
                "output": [
                    "COMFY_DYNAMICCOMBO_V3",
                    {"options": [
                        {"key": "depth", "inputs": {"required": {
                            "normalization": ["COMBO", {"options": ["v2_style", "min_max"]}],
                            "apply_sky_clip": ["BOOLEAN", {"default": False}],
                        }}},
                        {"key": "confidence", "inputs": {"required": {
                            "colored": ["BOOLEAN", {"default": False}],
                        }}},
                    ]},
                ]
            },
            "optional": {},
            "hidden": {},
        }
        unknown, missing = __import__(
            "generation.vace_preflight", fromlist=["_node_input_compatibility"]
        )._node_input_compatibility(input_spec, {
            "output": "depth",
            "output.normalization": "v2_style",
            "output.apply_sky_clip": False,
        })
        self.assertEqual(unknown, [])
        self.assertEqual(missing, [])

    def test_preflight_rejects_missing_required_dynamic_combo_child(self):
        input_spec = {
            "required": {
                "output": [
                    "COMFY_DYNAMICCOMBO_V3",
                    {"options": [
                        {"key": "depth", "inputs": {"required": {
                            "normalization": ["COMBO", {}],
                            "apply_sky_clip": ["BOOLEAN", {}],
                        }}},
                    ]},
                ]
            },
            "optional": {},
            "hidden": {},
        }
        from generation.vace_preflight import _node_input_compatibility
        unknown, missing = _node_input_compatibility(input_spec, {
            "output": "depth", "output.normalization": "v2_style",
        })
        self.assertEqual(unknown, [])
        self.assertEqual(missing, ["output.apply_sky_clip"])

    def test_preflight_fails_when_da3_checkpoint_is_missing(self):
        names = {node["class_type"] for node in self.template["workflow"].values()}
        info = {name: {"input": {"required": {}, "optional": {}, "hidden": {}}} for name in names}
        for node in self.template["workflow"].values():
            info[node["class_type"]]["input"]["required"].update(node["inputs"])
        responses = {
            "/system_stats": {"devices": [{"name": "Mock GPU"}]},
            "/object_info": info,
            "/models/diffusion_models": ["wan2.1_vace_1.3B_fp16.safetensors"],
            "/models/text_encoders": ["umt5_xxl_fp8_e4m3fn_scaled.safetensors"],
            "/models/vae": ["wan_2.1_vae.safetensors"],
            "/models/geometry_estimation": [],
        }
        with patch("generation.vace_preflight._get_json",
                   side_effect=lambda server, path, timeout: responses[path]):
            report = inspect_vace_runtime("http://comfy.test", self.template)
        self.assertFalse(report["ready_for_generation"])
        self.assertFalse(report["checks"]["models"]["details"]["geometry_estimation"]["available"])


if __name__ == "__main__":
    unittest.main()
