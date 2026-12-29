import json
import tempfile
import unittest
from pathlib import Path

from production.comfyui_workflow_builder import (
    build_model_workflow_template, inspect_api_workflow,
)


class ComfyUIWorkflowBuilderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "workflows").mkdir()
        self.source = self.root / "workflows/exported-api.json"
        self.source.write_text(json.dumps({
            "10": {"class_type": "TextEncode", "inputs": {"text": "old prompt"}},
            "20": {"class_type": "VideoSampler", "inputs": {
                "width": 512, "height": 512, "length": 17, "seed": 1}},
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_inspect_returns_node_list_and_binding_candidates(self):
        report = inspect_api_workflow(self.root, "workflows/exported-api.json")
        self.assertEqual(report["node_count"], 2)
        self.assertIn("10.inputs.text", [x["path"] for x in report["binding_candidates"]])
        self.assertIn("20.inputs.width", [x["path"] for x in report["binding_candidates"]])

    def test_builds_wan_template_using_real_export_and_bindings(self):
        result = build_model_workflow_template(self.root, {
            "model_family": "wan", "model_name": "wan-local",
            "source_workflow_path": "workflows/exported-api.json",
            "output_template_path": "workflows/wan-template.json",
            "bindings": {"prompt": "10.inputs.text", "width": "20.inputs.width",
                         "height": "20.inputs.height", "frames": "20.inputs.length",
                         "seed": "20.inputs.seed"},
        })
        saved = json.loads((self.root / result["template_path"]).read_text())
        self.assertEqual(result["status"], "created")
        self.assertEqual(saved["model_family"], "wan")
        self.assertEqual(saved["workflow"]["10"]["class_type"], "TextEncode")
        self.assertEqual(saved["bindings"]["frames"], "20.inputs.length")
        self.assertEqual(saved["profile"]["fps"], 16)

    def test_supports_duration_and_fps_instead_of_frames(self):
        result = build_model_workflow_template(self.root, {
            "model_family": "ltx_video", "source_workflow_path": "workflows/exported-api.json",
            "output_template_path": "workflows/ltx-template.json",
            "bindings": {"prompt": "10.inputs.text", "width": "20.inputs.width",
                         "height": "20.inputs.height", "fps": "20.inputs.seed",
                         "duration_seconds": "20.inputs.length"},
        })
        self.assertEqual(result["model_family"], "ltx_video")

    def test_requires_smoke_test_bindings(self):
        with self.assertRaisesRegex(ValueError, "bind frames"):
            build_model_workflow_template(self.root, {
                "model_family": "generic", "source_workflow_path": "workflows/exported-api.json",
                "output_template_path": "workflows/bad.json",
                "bindings": {"prompt": "10.inputs.text", "width": "20.inputs.width",
                             "height": "20.inputs.height"},
            })

    def test_rejects_nonexistent_binding_and_output_overwrite(self):
        payload = {"model_family": "wan", "source_workflow_path": "workflows/exported-api.json",
                   "output_template_path": "workflows/wan-template.json",
                   "bindings": {"prompt": "10.inputs.missing", "width": "20.inputs.width",
                                "height": "20.inputs.height", "frames": "20.inputs.length"}}
        with self.assertRaisesRegex(ValueError, "does not exist"):
            build_model_workflow_template(self.root, payload)
        payload["bindings"]["prompt"] = "10.inputs.text"
        build_model_workflow_template(self.root, payload)
        with self.assertRaisesRegex(ValueError, "already exists"):
            build_model_workflow_template(self.root, payload)

    def test_rejects_path_escape_and_invalid_profile(self):
        with self.assertRaisesRegex(ValueError, "escapes"):
            inspect_api_workflow(self.root, "../outside.json")
        payload = {"model_family": "wan", "source_workflow_path": "workflows/exported-api.json",
                   "output_template_path": "workflows/bad.json", "fps": 500,
                   "bindings": {"prompt": "10.inputs.text", "width": "20.inputs.width",
                                "height": "20.inputs.height", "frames": "20.inputs.length"}}
        with self.assertRaisesRegex(ValueError, "safe limits"):
            build_model_workflow_template(self.root, payload)


    def test_builds_guarded_hunyuanvideo15_step_distilled_i2v_template(self):
        model = "hunyuanvideo1.5_480p_i2v_step_distilled_fp8_scaled.safetensors"
        workflow = {
            "1": {"class_type": "LoadImage", "inputs": {"image": "start.png"}},
            "2": {"class_type": "UNETLoader", "inputs": {"unet_name": model}},
            "3": {"class_type": "HunyuanVideo15ImageToVideo", "inputs": {
                "positive": ["8", 0], "negative": ["9", 0], "vae": ["10", 0], "start_image": ["1", 0], "width": 848, "height": 480, "length": 33}},
            "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "A cinematic scene"}},
            "5": {"class_type": "BasicScheduler", "inputs": {"steps": 8}},
            "6": {"class_type": "CFGGuider", "inputs": {"cfg": 1}},
            "7": {"class_type": "ModelSamplingSD3", "inputs": {"shift": 7}},
            "8": {"class_type": "CLIPTextEncode", "inputs": {"text": "positive"}},
            "9": {"class_type": "CLIPTextEncode", "inputs": {"text": "negative"}},
            "10": {"class_type": "VAELoader", "inputs": {"vae_name": "hunyuanvideo15_vae_fp16.safetensors"}},
        }
        self.source.write_text(json.dumps(workflow), encoding="utf-8")
        result = build_model_workflow_template(self.root, {
            "model_family": "hunyuanvideo15_i2v_step_distilled", "model_name": model,
            "source_workflow_path": "workflows/exported-api.json",
            "output_template_path": "workflows/hunyuan15-template.json",
            "bindings": {
                "prompt": "4.inputs.text", "width": "3.inputs.width",
                "height": "3.inputs.height", "frames": "3.inputs.length",
                "reference_image_filename": "1.inputs.image", "steps": "5.inputs.steps",
                "cfg": "6.inputs.cfg", "flow_shift": "7.inputs.shift",
            },
        })
        saved = json.loads((self.root / result["template_path"]).read_text())
        self.assertEqual(saved["task"], "image-to-video")
        self.assertEqual(saved["quality_profiles"]["balanced"]["steps"], 8)
        self.assertEqual(saved["quality_profiles"]["maximum"]["steps"], 12)
        self.assertEqual(saved["reference_conditioning"]["workflow_input"]["input"], "start_image")
        self.assertEqual(saved["frame_count_constraint"], {"multiple": 4, "offset": 1})

    def test_hunyuan15_rejects_disconnected_reference_image(self):
        model = "hunyuanvideo1.5_480p_i2v_step_distilled_fp8_scaled.safetensors"
        workflow = {
            "1": {"class_type": "LoadImage", "inputs": {"image": "start.png"}},
            "2": {"class_type": "UNETLoader", "inputs": {"unet_name": model}},
            "3": {"class_type": "HunyuanVideo15ImageToVideo", "inputs": {
                "positive": ["8", 0], "negative": ["9", 0], "vae": ["10", 0], "start_image": ["9", 0], "width": 848, "height": 480, "length": 33}},
            "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "prompt"}},
            "5": {"class_type": "BasicScheduler", "inputs": {"steps": 8}},
            "6": {"class_type": "CFGGuider", "inputs": {"cfg": 1}},
            "7": {"class_type": "ModelSamplingSD3", "inputs": {"shift": 7}},
        }
        self.source.write_text(json.dumps(workflow), encoding="utf-8")
        payload = {
            "model_family": "hunyuanvideo15_i2v_step_distilled", "model_name": model,
            "source_workflow_path": "workflows/exported-api.json",
            "output_template_path": "workflows/hunyuan15-template.json",
            "bindings": {
                "prompt": "4.inputs.text", "width": "3.inputs.width",
                "height": "3.inputs.height", "frames": "3.inputs.length",
                "reference_image_filename": "1.inputs.image", "steps": "5.inputs.steps",
                "cfg": "6.inputs.cfg", "flow_shift": "7.inputs.shift",
            },
        }
        with self.assertRaisesRegex(ValueError, "must connect directly"):
            build_model_workflow_template(self.root, payload)


if __name__ == "__main__":
    unittest.main()
