import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from production.smoke_tests import run_piper_smoke_test, inspect_comfyui, run_comfyui_image_smoke_test, run_comfyui_video_smoke_test, _comfy_server_url


class PiperSmokeTestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "voices").mkdir()
        self.voice = self.root / "voices/test-voice.onnx"
        self.voice.write_bytes(b"fake model bytes")
        Path(str(self.voice) + ".json").write_text("{}", encoding="utf-8")
        (self.root / "build").mkdir()
        (self.root / "build/resource-inventory.json").write_text(json.dumps({
            "models": [{"name": self.voice.name, "path": "voices/test-voice.onnx",
                        "format": ".onnx", "kind": "piper_voice"}]
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_requires_inventory_and_matching_voice_config(self):
        Path(str(self.voice) + ".json").unlink()
        with patch("production.smoke_tests.shutil.which", return_value="/usr/bin/piper"):
            with self.assertRaisesRegex(ValueError, "config is missing"):
                run_piper_smoke_test(self.root, "voices/test-voice.onnx", "Hello.")

    def test_rejects_model_not_in_latest_inventory(self):
        with self.assertRaisesRegex(ValueError, "not present"):
            run_piper_smoke_test(self.root, "voices/other.onnx", "Hello.")

    def test_rejects_oversized_or_empty_text(self):
        with self.assertRaisesRegex(ValueError, "1-500"):
            run_piper_smoke_test(self.root, "voices/test-voice.onnx", " ")
        with self.assertRaisesRegex(ValueError, "1-500"):
            run_piper_smoke_test(self.root, "voices/test-voice.onnx", "x" * 501)

    def test_runs_piper_and_verifies_generated_wav(self):
        def fake_piper(command, input, capture_output, text, timeout, check):
            output = Path(command[command.index("--output_file") + 1])
            with wave.open(str(output), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(22050)
                wav.writeframes(b"\\x00\\x00" * 2205)
            class Result:
                returncode = 0
                stdout = ""
                stderr = ""
            return Result()

        with patch("production.smoke_tests.shutil.which", return_value="/usr/bin/piper"), \
             patch("production.smoke_tests.subprocess.run", side_effect=fake_piper) as run:
            report = run_piper_smoke_test(self.root, "voices/test-voice.onnx", "Hello there.")
        self.assertEqual(report["status"], "smoke_test_passed")
        self.assertTrue(report["runtime_verified"])
        self.assertEqual(report["sample_rate_hz"], 22050)
        self.assertTrue((self.root / report["output_path"]).is_file())
        self.assertEqual(run.call_args.kwargs["timeout"], 120)


class ComfyUISmokeTestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.checkpoint = self.root / "ComfyUI/models/checkpoints/test.safetensors"
        self.checkpoint.parent.mkdir(parents=True)
        self.checkpoint.write_bytes(b"checkpoint metadata")
        self.video_model = self.root / "ComfyUI/models/video_models/video-test.safetensors"
        self.video_model.parent.mkdir(parents=True)
        self.video_model.write_bytes(b"video model metadata")
        (self.root / "build").mkdir()
        (self.root / "build/resource-inventory.json").write_text(json.dumps({
            "models": [
                {"name": "test.safetensors", "path": "ComfyUI/models/checkpoints/test.safetensors",
                 "format": ".safetensors", "kind": "image_checkpoint"},
                {"name": "video-test.safetensors", "path": "ComfyUI/models/video_models/video-test.safetensors",
                 "format": ".safetensors", "kind": "video_model"},
            ]
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_comfyui_server_rejects_non_loopback_hosts(self):
        with self.assertRaisesRegex(ValueError, "localhost"):
            _comfy_server_url("http://example.com:8188")
        with self.assertRaisesRegex(ValueError, "localhost"):
            _comfy_server_url("https://127.0.0.1:8188")

    def test_inspect_comfyui_reports_checkpoint_choices_and_devices(self):
        with patch("production.smoke_tests._comfy_get", side_effect=[
            ({"system": {"comfyui_version": "test"}, "devices": [{"name": "GPU", "type": "cuda",
              "vram_total": 8000, "vram_free": 6000}]}, "application/json"),
            ({"CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["test.safetensors"]]}}}}, "application/json"),
        ]), patch("production.smoke_tests._reference_conditioning_capabilities", return_value={
            "ipadapter": {"model_inventory": {}}, "wan22_i2v": {}}), \
             patch("production.smoke_tests._hunyuan_video15_capabilities", return_value={"status": "required_nodes_missing"}):
            report = inspect_comfyui()
        self.assertEqual(report["status"], "connected")
        self.assertEqual(report["installed_checkpoints"], ["test.safetensors"])
        self.assertEqual(report["devices"][0]["name"], "GPU")

    def test_hunyuan_video15_readiness_checks_real_nodes_and_required_model_files(self):
        from production.smoke_tests import _hunyuan_video15_capabilities
        required_nodes = {
            "HunyuanVideo15ImageToVideo", "DualCLIPLoader", "UNETLoader",
            "VAELoader", "CLIPVisionLoader", "CLIPVisionEncode",
            "ModelSamplingSD3", "SamplerCustomAdvanced", "CreateVideo", "SaveVideo",
        }
        with patch("production.smoke_tests._optional_comfy_node_info",
                   side_effect=lambda server, name: {"input": {"required": {"test": ["STRING"]}}}
                   if name in required_nodes else {}):
            inventory = {
                "diffusion_models": {"status": "listed", "files": [
                    "hunyuanvideo1.5_480p_i2v_step_distilled_fp8_scaled.safetensors"]},
                "text_encoders": {"status": "listed", "files": [
                    "qwen_2.5_vl_7b_fp8_scaled.safetensors", "byt5_small_glyphxl_fp16.safetensors"]},
                "clip_vision": {"status": "listed", "files": ["sigclip_vision_patch14_384.safetensors"]},
                "vae": {"status": "listed", "files": ["hunyuanvideo15_vae_fp16.safetensors"]},
            }
            report = _hunyuan_video15_capabilities("http://127.0.0.1:8188", inventory)
        self.assertEqual(report["status"], "runtime_components_detected_unverified")
        self.assertEqual(report["missing_model_files"], [])
        self.assertEqual(report["missing_nodes"], [])
        self.assertIn("does not add VRAM", report["hardware_requirement_note"])
        self.assertIn("No files were downloaded", report["scope"])
        self.assertEqual(report["workflow_validation_status"], "not_validated")
        self.assertIn("720p_i2v_fp16", report["workflow_validation_note"])
        self.assertIn("not a validated API workflow", report["workflow_validation_note"])

    def test_hunyuan_video15_readiness_reports_missing_runtime_dependencies(self):
        from production.smoke_tests import _hunyuan_video15_capabilities
        with patch("production.smoke_tests._optional_comfy_node_info", return_value={}):
            report = _hunyuan_video15_capabilities("http://127.0.0.1:8188", {})
        self.assertEqual(report["status"], "required_nodes_missing")
        self.assertGreater(len(report["missing_nodes"]), 0)
        self.assertGreater(len(report["missing_model_files"]), 0)

    def test_image_smoke_test_requires_checkpoint_reported_by_comfyui(self):
        with patch("production.smoke_tests.inspect_comfyui", return_value={
            "checkpoint_loader_available": True, "installed_checkpoints": ["another.safetensors"]}):
            with self.assertRaisesRegex(RuntimeError, "not listed"):
                run_comfyui_image_smoke_test(self.root,
                    "ComfyUI/models/checkpoints/test.safetensors", "A test image")

    def test_image_smoke_test_downloads_and_reports_verified_png(self):
        from types import SimpleNamespace
        def download(server, uri, destination, maximum, suffixes):
            path = Path(str(destination) + ".png")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"fake-png")
            return {"path": str(path), "size_bytes": path.stat().st_size, "content_type": "image/png"}
        with patch("production.smoke_tests.inspect_comfyui", return_value={
            "checkpoint_loader_available": True, "installed_checkpoints": ["test.safetensors"]}), \
             patch("generation.comfyui.ComfyUIImageAdapter.generate",
                   return_value=SimpleNamespace(output_uri="http://127.0.0.1:8188/view?filename=sample.png")) as generate, \
             patch("production.smoke_tests._download_comfy_output", side_effect=download):
            report = run_comfyui_image_smoke_test(self.root,
                "ComfyUI/models/checkpoints/test.safetensors", "A test image")
        self.assertEqual(report["status"], "smoke_test_passed")
        self.assertTrue((self.root / report["output_path"]).is_file())
        self.assertEqual(generate.call_args.args[0].width, 512)

    def test_video_smoke_test_requires_template_referencing_selected_model(self):
        template = self.root / "build/video-template.json"
        template.write_text(json.dumps({"workflow": {"1": {"inputs": {"model": "wrong.safetensors"}}},
                                        "bindings": {"prompt": "1.inputs.prompt", "frames": "1.inputs.frames", "width": "1.inputs.width", "height": "1.inputs.height"}}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "does not visibly reference"):
            run_comfyui_video_smoke_test(self.root,
                "ComfyUI/models/video_models/video-test.safetensors",
                "build/video-template.json", "A short test clip")

    def test_video_smoke_test_verifies_video_stream(self):
        from types import SimpleNamespace
        template = self.root / "build/video-template.json"
        template.write_text(json.dumps({"workflow": {"1": {"inputs": {"model": "video-test.safetensors",
            "prompt": "", "frames": 8, "width": 512, "height": 512}}}, "bindings": {"prompt": "1.inputs.prompt", "frames": "1.inputs.frames", "width": "1.inputs.width", "height": "1.inputs.height"}}), encoding="utf-8")
        def download(server, uri, destination, maximum, suffixes):
            path = Path(str(destination) + ".mp4")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fake mp4 bytes")
            return {"path": str(path), "size_bytes": path.stat().st_size, "content_type": "video/mp4"}
        class Probe:
            returncode = 0
            stdout = json.dumps({"format": {"duration": "1.0"},
                                 "streams": [{"codec_type": "video", "width": 512, "height": 512}]})
        with patch("generation.video.ComfyUIWorkflowVideoAdapter.generate",
                   return_value=SimpleNamespace(output_uri="http://127.0.0.1:8188/view?filename=clip.mp4")), \
             patch("production.smoke_tests._download_comfy_output", side_effect=download), \
             patch("production.smoke_tests.shutil.which", return_value="/usr/bin/ffprobe"), \
             patch("production.smoke_tests.subprocess.run", return_value=Probe()):
            report = run_comfyui_video_smoke_test(self.root,
                "ComfyUI/models/video_models/video-test.safetensors",
                "build/video-template.json", "A short test clip")
        self.assertEqual(report["status"], "smoke_test_passed")
        self.assertEqual(report["streams"][0]["codec_type"], "video")


if __name__ == "__main__":
    unittest.main()
