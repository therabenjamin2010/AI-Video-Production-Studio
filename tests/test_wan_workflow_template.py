import json
import unittest
from pathlib import Path

from generation.video import VideoGenerationRequest, build_bound_workflow


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = ROOT / "workflows" / "wan21_t2v_1_3b_api.json"


class Wan21ApiWorkflowTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))

    def test_template_has_api_shape_and_expected_model_files(self):
        self.assertEqual(self.template["workflow_format"], "comfyui_api")
        workflow = self.template["workflow"]
        self.assertEqual(workflow["37"]["class_type"], "UNETLoader")
        self.assertEqual(
            workflow["37"]["inputs"]["unet_name"],
            "wan2.1_t2v_1.3B_fp16.safetensors",
        )
        self.assertEqual(
            workflow["38"]["inputs"]["clip_name"],
            "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
        )
        self.assertEqual(
            workflow["39"]["inputs"]["vae_name"],
            "wan_2.1_vae.safetensors",
        )

    def test_all_graph_links_point_to_existing_nodes(self):
        workflow = self.template["workflow"]
        for node_id, node in workflow.items():
            for value in node["inputs"].values():
                if (isinstance(value, list) and len(value) == 2
                        and isinstance(value[0], str)
                        and value[0].isdigit()
                        and isinstance(value[1], int)):
                    self.assertIn(value[0], workflow, f"broken link from node {node_id}")

    def test_bindings_build_a_bounded_short_clip_request(self):
        request = VideoGenerationRequest(
            job_id="wan-smoke-001",
            project_id="studio-test",
            scene_id="scene-001",
            shot_id="shot-001",
            prompt="A red kite flying over a beach.",
            negative_prompt="flicker, blur",
            duration_seconds=1.0,
            width=832,
            height=480,
            fps=16,
            seed=42,
        )
        workflow = build_bound_workflow(self.template, request)
        self.assertEqual(workflow["6"]["inputs"]["text"], request.prompt)
        self.assertEqual(workflow["7"]["inputs"]["text"], request.negative_prompt)
        self.assertEqual(workflow["3"]["inputs"]["seed"], 42)
        self.assertEqual(workflow["40"]["inputs"]["width"], 832)
        self.assertEqual(workflow["40"]["inputs"]["height"], 480)
        self.assertEqual(workflow["40"]["inputs"]["length"], 17)
        self.assertEqual(workflow["49"]["inputs"]["fps"], 16)
        self.assertEqual((workflow["40"]["inputs"]["length"] - 1) % 4, 0)
        self.assertEqual(workflow["50"]["class_type"], "SaveVideo")

    def test_every_studio_binding_targets_an_existing_node_input(self):
        workflow = self.template["workflow"]
        for variable, path in self.template["bindings"].items():
            parts = path.split(".")
            self.assertEqual(len(parts), 3, f"invalid binding for {variable}")
            node_id, section, input_name = parts
            self.assertEqual(section, "inputs")
            self.assertIn(node_id, workflow, f"binding node missing for {variable}")
            self.assertIn(input_name, workflow[node_id]["inputs"],
                          f"binding input missing for {variable}")

    def test_wan_video_graph_connects_sampler_to_decoder_and_saver(self):
        workflow = self.template["workflow"]
        self.assertEqual(workflow["3"]["inputs"]["model"], ["48", 0])
        self.assertEqual(workflow["3"]["inputs"]["latent_image"], ["40", 0])
        self.assertEqual(workflow["8"]["inputs"]["samples"], ["3", 0])
        self.assertEqual(workflow["49"]["inputs"]["images"], ["8", 0])
        self.assertEqual(workflow["50"]["inputs"]["video"], ["49", 0])

    def test_template_has_no_external_custom_node_classes(self):
        custom = {
            "WanVideoModelLoader", "WanVideoSampler", "VHS_VideoCombine",
            "WanVideoDecode", "WanVideoTextEncode",
        }
        classes = {node["class_type"] for node in self.template["workflow"].values()}
        self.assertTrue(custom.isdisjoint(classes))


if __name__ == "__main__":
    unittest.main()
