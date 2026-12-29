import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from generation.image import ImageGenerationResult
from production.generation_launcher import (
    prepare_generation_job, approve_generation_job, execute_approved_generation_job,
    get_generation_job, _job_path,
)


class GenerationLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "build").mkdir()
        (self.root / "workflows").mkdir()
        self.template = self.root / "workflows/video.json"
        self.template.write_text(json.dumps({
            "workflow": {"1": {"class_type": "SaveVideo", "inputs": {"text": "x", "w": 512, "h": 288, "frames": 8, "steps": 6}}},
            "bindings": {"prompt": "1.inputs.text", "width": "1.inputs.w", "height": "1.inputs.h", "frames": "1.inputs.frames", "steps": "1.inputs.steps"},
        }))
        checkpoint = self.root / "ComfyUI/models/checkpoints/checkpoint.safetensors"
        checkpoint.parent.mkdir(parents=True)
        checkpoint.write_bytes(b"test")
        self.model = {"path": "ComfyUI/models/checkpoints/checkpoint.safetensors", "_resolved_path": checkpoint}
        self.inspect_patcher = patch("production.generation_launcher.inspect_comfyui",
            return_value={"checkpoint_loader_available": True,
                          "installed_checkpoints": ["checkpoint.safetensors"]})
        self.inspect_patcher.start()

    def tearDown(self):
        self.inspect_patcher.stop()
        self.temp.cleanup()

    def image_payload(self, job_id="img-1"):
        return {"engine": "image", "job_id": job_id, "model_path": "models/checkpoint.safetensors",
                "prompt": "A test image", "width": 512, "height": 512}

    def video_payload(self, job_id="vid-1"):
        return {"engine": "video", "job_id": job_id, "model_path": "models/wan.safetensors",
                "workflow_template_path": "workflows/video.json", "prompt": "A test clip",
                "width": 512, "height": 288, "fps": 8, "duration_seconds": 1}

    @patch("production.generation_launcher._inventory_model")
    def test_prepare_image_job_does_not_start_generation(self, inventory):
        inventory.return_value = self.model
        result = prepare_generation_job(self.root, self.image_payload())
        self.assertEqual(result["job"]["status"], "awaiting_approval")
        self.assertFalse(result["job"]["result"])
        self.assertTrue(_job_path(self.root, "img-1").is_file())

    @patch("production.generation_launcher.assess_pre_generation_readiness")
    @patch("production.generation_launcher._inventory_model")
    def test_video_job_requires_exact_readiness_success(self, inventory, readiness):
        inventory.return_value = self.model
        readiness.return_value = {"status": "ready_for_smoke_test"}
        with self.assertRaisesRegex(ValueError, "must be smoke_test_passed"):
            prepare_generation_job(self.root, self.video_payload())
        readiness.return_value = {"status": "smoke_test_passed",
            "workflow_template_sha256": __import__("hashlib").sha256(self.template.read_bytes()).hexdigest(),
            "stages": {"workflow_validation": {"status": "passed"},
                "model_matching": {"status": "compatible", "selectors": [{"workflow_value": "wan.safetensors",
                "inventory_matches": [{"path": "models/wan.safetensors"}]}]},
                "hardware_advice": {"status": "measured_gpu_heuristic"},
                "video_smoke_test": {"model_path": "models/wan.safetensors"}}}
        result = prepare_generation_job(self.root, self.video_payload())
        self.assertEqual(result["job"]["status"], "awaiting_approval")

    @patch("production.generation_launcher.assess_pre_generation_readiness")
    @patch("production.generation_launcher._inventory_model")
    def test_maximum_quality_requires_measured_gpu_readiness(self, inventory, readiness):
        inventory.return_value = self.model
        readiness.return_value = {"status": "smoke_test_passed",
            "workflow_template_sha256": __import__("hashlib").sha256(self.template.read_bytes()).hexdigest(),
            "stages": {"workflow_validation": {"status": "passed"},
                "model_matching": {"status": "compatible", "selectors": [{"workflow_value": "wan.safetensors",
                    "inventory_matches": [{"path": "models/wan.safetensors"}]}]},
                "hardware_advice": {"status": "unknown"},
                "video_smoke_test": {"model_path": "models/wan.safetensors"}}}
        payload = self.video_payload("vid-max-blocked")
        payload["quality_mode"] = "maximum"
        with self.assertRaisesRegex(ValueError, "measured GPU readiness"):
            prepare_generation_job(self.root, payload)

    @patch("production.generation_launcher.assess_pre_generation_readiness")
    @patch("production.generation_launcher._inventory_model")
    def test_selected_quality_mode_is_saved_with_video_job(self, inventory, readiness):
        inventory.return_value = self.model
        readiness.return_value = {"status": "smoke_test_passed",
            "workflow_template_sha256": __import__("hashlib").sha256(self.template.read_bytes()).hexdigest(),
            "stages": {"workflow_validation": {"status": "passed"},
                "model_matching": {"status": "compatible", "selectors": [{"workflow_value": "wan.safetensors",
                    "inventory_matches": [{"path": "models/wan.safetensors"}]}]},
                "hardware_advice": {"status": "measured_gpu_heuristic"},
                "video_smoke_test": {"model_path": "models/wan.safetensors"}}}
        payload = self.video_payload("vid-max-mode")
        payload["quality_mode"] = "maximum"
        result = prepare_generation_job(self.root, payload)
        self.assertEqual(result["job"]["quality_mode"], "maximum")

    @patch("production.generation_launcher.localize_video_manifest")
    @patch("production.generation_launcher.ComfyUIWorkflowVideoAdapter")
    @patch("production.generation_launcher.assess_pre_generation_readiness")
    @patch("production.generation_launcher._inventory_model")
    def test_video_worker_passes_approved_shot_reference(self, inventory, readiness, adapter_cls, localize):
        inventory.return_value = self.model
        readiness.return_value = {"status": "smoke_test_passed",
            "workflow_template_sha256": __import__("hashlib").sha256(self.template.read_bytes()).hexdigest(),
            "stages": {"workflow_validation": {"status": "passed"},
                "model_matching": {"status": "compatible", "selectors": [{"workflow_value": "wan.safetensors",
                "inventory_matches": [{"path": "models/wan.safetensors"}]}]},
                "hardware_advice": {"status": "measured_gpu_heuristic"},
                "video_smoke_test": {"model_path": "models/wan.safetensors"}}}
        adapter = adapter_cls.return_value
        adapter.generate.return_value.to_dict.return_value = {"job_id": "vid-ref", "backend": "comfyui-workflow",
            "status": "succeeded", "output_uri": "http://127.0.0.1:8188/view?filename=clip.mp4"}
        localize.return_value = {"results": [{"job_id": "vid-ref", "downloaded_locally": True,
            "output_uri": "build/generated_video/vid-ref.mp4"}]}
        payload = self.video_payload("vid-ref")
        payload["quality_mode"] = "maximum"
        payload["shot_metadata"] = {"reference_image_filename": "shot-01.png",
                                    "reference_asset_ids": ["shot-ref-01"],
                                    "selected_reference_asset_id": "shot-ref-01"}
        prepare_generation_job(self.root, payload)
        approve_generation_job(self.root, "vid-ref", "Director", "approval-vid-ref")
        execute_approved_generation_job(self.root, "vid-ref")
        for _ in range(100):
            status = get_generation_job(self.root, "vid-ref")
            if status["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.01)
        self.assertEqual(status["status"], "succeeded")
        video_request = adapter.generate.call_args.args[0]
        self.assertEqual(video_request.reference_image_filename, "shot-01.png")
        self.assertEqual(video_request.reference_asset_ids, ("shot-ref-01",))
        self.assertEqual(video_request.reference_image_asset_id, "shot-ref-01")
        self.assertEqual(video_request.quality_mode, "maximum")

    def test_svd_xt_job_prepares_without_comfyui_inventory_or_workflow(self):
        reference = self.root / "build/reference.png"
        reference.write_bytes(b"not decoded during preparation")
        payload = {"engine": "video", "video_backend": "svd-xt-diffusers",
            "job_id": "svd-prepare", "prompt": "A cinematic test shot",
            "reference_image_path": "build/reference.png", "quality_mode": "balanced",
            "width": 1024, "height": 576, "fps": 7, "duration_seconds": 25 / 7}
        with patch("production.generation_launcher._inventory_model") as inventory, \
             patch("production.generation_launcher.assess_pre_generation_readiness") as readiness:
            result = prepare_generation_job(self.root, payload)
        inventory.assert_not_called()
        readiness.assert_not_called()
        self.assertEqual(result["job"]["video_backend"], "svd-xt-diffusers")
        self.assertIsNone(result["job"]["workflow_template_path"])
        self.assertEqual(result["job"]["request"]["reference_image_path"], "build/reference.png")

    def test_svd_xt_rejects_maximum_quality_and_wrong_profile(self):
        reference = self.root / "build/reference.png"
        reference.write_bytes(b"placeholder")
        payload = {"engine": "video", "video_backend": "svd-xt-diffusers",
            "job_id": "svd-max", "prompt": "A cinematic test shot",
            "reference_image_path": "build/reference.png", "quality_mode": "maximum",
            "width": 1024, "height": 576, "fps": 7, "duration_seconds": 25 / 7}
        with self.assertRaisesRegex(ValueError, "Balanced Quality"):
            prepare_generation_job(self.root, payload)
        payload["job_id"] = "svd-profile"
        payload["quality_mode"] = "balanced"
        payload["fps"] = 24
        with self.assertRaisesRegex(ValueError, "fixed profile"):
            prepare_generation_job(self.root, payload)

    @patch("generation.svd_xt_adapter.StableVideoDiffusionXTAdapter")
    def test_approved_svd_xt_job_uses_local_adapter_and_saves_output(self, adapter_cls):
        reference = self.root / "build/reference.png"
        reference.write_bytes(b"placeholder")
        output = self.root / "build/generated_video/svd-worker-svd-xt.mp4"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"fake-mp4")
        adapter = adapter_cls.return_value
        adapter.generate.return_value.to_dict.return_value = {
            "job_id": "svd-worker", "backend": "svd-xt-diffusers", "status": "succeeded",
            "output_uri": str(output), "model_name": "stabilityai/stable-video-diffusion-img2vid-xt-1-1"}
        payload = {"engine": "video", "video_backend": "svd-xt-diffusers",
            "job_id": "svd-worker", "prompt": "A cinematic test shot",
            "reference_image_path": "build/reference.png", "quality_mode": "balanced",
            "width": 1024, "height": 576, "fps": 7, "duration_seconds": 25 / 7}
        prepare_generation_job(self.root, payload)
        approve_generation_job(self.root, "svd-worker", "Director", "approval-svd-worker")
        execute_approved_generation_job(self.root, "svd-worker")
        for _ in range(100):
            status = get_generation_job(self.root, "svd-worker")
            if status["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.01)
        self.assertEqual(status["status"], "succeeded")
        self.assertEqual(status["result"]["local_output"]["path"],
                         "build/generated_video/svd-worker-svd-xt.mp4")
        video_request = adapter.generate.call_args.args[0]
        self.assertEqual(video_request.reference_image_path, str(reference))
        self.assertEqual(video_request.fps, 7)
        self.assertEqual(video_request.width, 1024)

    @patch("production.generation_launcher._inventory_model")
    def test_duplicate_job_id_is_rejected(self, inventory):
        inventory.return_value = self.model
        prepare_generation_job(self.root, self.image_payload())
        with self.assertRaisesRegex(ValueError, "already exists"):
            prepare_generation_job(self.root, self.image_payload())

    @patch("production.generation_launcher._inventory_model")
    def test_approval_requires_named_reviewer_and_is_bound_to_request(self, inventory):
        inventory.return_value = self.model
        prepare_generation_job(self.root, self.image_payload())
        with self.assertRaisesRegex(ValueError, "named reviewer"):
            approve_generation_job(self.root, "img-1", "", "approval-1")
        approve_generation_job(self.root, "img-1", "Director", "approval-1")
        path = _job_path(self.root, "img-1")
        job = json.loads(path.read_text())
        job["prompt"] = "tampered after approval"
        path.write_text(json.dumps(job))
        with self.assertRaisesRegex(ValueError, "changed after approval"):
            execute_approved_generation_job(self.root, "img-1")

    @patch("production.generation_launcher._localize_image")
    @patch("production.generation_launcher.ComfyUIImageAdapter")
    @patch("production.generation_launcher._inventory_model")
    def test_approved_image_job_executes_in_background(self, inventory, adapter_cls, localize):
        inventory.return_value = self.model
        adapter = adapter_cls.return_value
        adapter.generate.return_value = ImageGenerationResult("img-2", "comfyui", "succeeded",
            output_uri="http://127.0.0.1:8188/view?filename=img.png")
        localize.return_value = {"path": "build/generated_images/img-2.png"}
        payload = self.image_payload("img-2")
        payload["shot_metadata"] = {"reference_image_filename": "hero-reference.png",
                                    "reference_asset_ids": ["hero-ref"]}
        prepare_generation_job(self.root, payload)
        approve_generation_job(self.root, "img-2", "Director", "approval-2")
        result = execute_approved_generation_job(self.root, "img-2")
        self.assertEqual(result["job"]["status"], "running")
        for _ in range(100):
            status = get_generation_job(self.root, "img-2")
            if status["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.01)
        self.assertEqual(status["status"], "succeeded")
        self.assertEqual(status["result"]["local_output"]["path"], "build/generated_images/img-2.png")
        image_request = adapter.generate.call_args.args[0]
        self.assertEqual(image_request.reference_image_filename, "hero-reference.png")
        self.assertEqual(image_request.reference_asset_ids, ("hero-ref",))
        approval = json.loads((self.root / "approvals/generation/approval-2.json").read_text())
        self.assertEqual(approval["execution_status"], "consumed")
        with self.assertRaisesRegex(ValueError, "requires an approved job"):
            execute_approved_generation_job(self.root, "img-2")

    @patch("production.generation_launcher.ComfyUIImageAdapter")
    @patch("production.generation_launcher._inventory_model")
    def test_failed_attempt_consumes_approval(self, inventory, adapter_cls):
        inventory.return_value = self.model
        adapter_cls.return_value.generate.side_effect = RuntimeError("GPU out of memory")
        prepare_generation_job(self.root, self.image_payload("img-fail"))
        approve_generation_job(self.root, "img-fail", "Director", "approval-fail")
        execute_approved_generation_job(self.root, "img-fail")
        for _ in range(100):
            status = get_generation_job(self.root, "img-fail")
            if status["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.01)
        self.assertEqual(status["status"], "failed")
        self.assertIn("GPU out of memory", status["error"])
        approval = json.loads((self.root / "approvals/generation/approval-fail.json").read_text())
        self.assertEqual(approval["execution_status"], "attempt_failed_consumed")

    @patch("production.generation_launcher._inventory_model")
    def test_status_poll_does_not_overwrite_worker_terminal_state(self, inventory):
        from production.generation_launcher import _ACTIVE, _write
        inventory.return_value = self.model
        prepared = prepare_generation_job(self.root, self.image_payload("img-poll-race"))
        job_path = _job_path(self.root, "img-poll-race")
        record = prepared["job"]
        record["status"] = "running"
        _write(job_path, record)
        _ACTIVE.pop("img-poll-race", None)

        class WorkerFinishesBeforeLock:
            def __enter__(self):
                latest = json.loads(job_path.read_text(encoding="utf-8"))
                latest["status"] = "failed"
                latest["error"] = "GPU out of memory"
                latest["history"].append({"status": "failed"})
                _write(job_path, latest)
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

        with patch("production.generation_launcher._LOCK", WorkerFinishesBeforeLock()):
            status = get_generation_job(self.root, "img-poll-race")
        self.assertEqual(status["status"], "failed")
        self.assertEqual(status["error"], "GPU out of memory")

    @patch("production.generation_launcher._inventory_model")
    def test_orphaned_running_job_is_marked_interrupted(self, inventory):
        from production.generation_launcher import _ACTIVE, _write
        inventory.return_value = self.model
        prepared = prepare_generation_job(self.root, self.image_payload("img-interrupted"))
        job_path = _job_path(self.root, "img-interrupted")
        record = prepared["job"]
        record["status"] = "running"
        _write(job_path, record)
        _ACTIVE.pop("img-interrupted", None)
        status = get_generation_job(self.root, "img-interrupted")
        self.assertEqual(status["status"], "interrupted")
        self.assertIn("Do not replay", status["progress"]["message"])

    @patch("production.generation_launcher._inventory_model")
    def test_execution_requires_approval(self, inventory):
        inventory.return_value = self.model
        prepare_generation_job(self.root, self.image_payload())
        with self.assertRaisesRegex(ValueError, "requires an approved job"):
            execute_approved_generation_job(self.root, "img-1")

    @patch("production.generation_launcher._inventory_model")
    @patch("production.generation_launcher.assess_pre_generation_readiness")
    def test_changed_video_template_blocks_preparation(self, readiness, inventory):
        inventory.return_value = {"path": "models/wan.safetensors"}
        readiness.return_value = {"status": "smoke_test_passed", "workflow_template_sha256": "wrong-hash"}
        with self.assertRaisesRegex(ValueError, "changed during readiness"):
            prepare_generation_job(self.root, self.video_payload())


if __name__ == "__main__":
    unittest.main()
