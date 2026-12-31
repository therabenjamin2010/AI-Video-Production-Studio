import json
import unittest
from unittest.mock import Mock

from generation.video import (
    ComfyUIWorkflowVideoAdapter, MockVideoAdapter, VideoGenerationError,
    VideoGenerationRequest, build_bound_workflow,
)
from generation.video_runner import build_video_requests, run_video_generation, _validate_required_blender_controls


class VideoGenerationTests(unittest.TestCase):
    def setUp(self):
        self.shots = [{
            "shot_id": "scene-01-shot-01", "project_id": "film-01", "scene_id": "scene-01",
            "duration_seconds": 4.0, "visual_action": "A woman enters a workshop.",
            "camera": {"shot_size": "medium", "angle": "eye_level", "movement": "tracking"},
            "continuity": {"character_ids": ["mara"]},
            "generation": {"video_prompt": "A cinematic tracking shot of Mara entering.",
                           "negative_prompt": "identity drift", "reference_asset_ids": ["mara-ref"]},
        }]

    def test_blender_handoff_validates_selected_mp4_and_project_shot_identity(self):
        import tempfile
        from pathlib import Path
        from production.blender_preview_handoff import build_blender_preview_handoff
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            clip = root / "camera.mp4"
            clip.write_bytes(bytes([0, 0, 0, 24]) + b"ftypisom" + bytes([0, 0]))
            manifest = root / "render_manifest.json"
            manifest.write_text(json.dumps({
                "render_type": "3d_reference_stills", "project_id": "film-01",
                "results": [{
                    "shot_id": "scene-01-shot-01",
                    "camera_animation_preview": {"status": "rendered", "output": "camera.mp4"},
                    "character_animation_preview": {"status": "rendered", "output": "missing-character.mp4"}
                }]
            }), encoding="utf-8")
            template = json.loads((Path(__file__).resolve().parents[1] /
                "workflows" / "wan2.1_vace_1.3b_depth_control_api.json").read_text(encoding="utf-8"))
            handoff = build_blender_preview_handoff(
                root, "render_manifest.json", self.shots, template, preview_kind="camera")
            self.assertEqual(handoff["status"], "compatible_vace_control_video")
            self.assertEqual(handoff["by_shot"]["scene-01-shot-01"]["previews"][0]["path"], "camera.mp4")
            self.assertEqual(handoff["compatible_reference_count"], 1)

    def test_blender_handoff_rejects_duplicate_shots_and_invalid_mp4(self):
        import tempfile
        from pathlib import Path
        from production.blender_preview_handoff import build_blender_preview_handoff
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "not-video.mp4").write_bytes(b"this is not an MP4 file")
            manifest = root / "render_manifest.json"
            base = {
                "render_type": "3d_reference_stills", "project_id": "film-01",
                "results": [
                    {"shot_id": "scene-01-shot-01", "camera_animation_preview":
                        {"status": "rendered", "output": "not-video.mp4"}},
                    {"shot_id": "scene-01-shot-01", "camera_animation_preview":
                        {"status": "not_requested", "output": None}}
                ]
            }
            manifest.write_text(json.dumps(base), encoding="utf-8")
            template = json.loads((Path(__file__).resolve().parents[1] /
                "workflows" / "wan2.1_vace_1.3b_depth_control_api.json").read_text(encoding="utf-8"))
            with self.assertRaisesRegex(ValueError, "duplicate Blender preview result"):
                build_blender_preview_handoff(root, "render_manifest.json", self.shots,
                                              template, preview_kind="camera")
            base["results"] = [base["results"][0]]
            manifest.write_text(json.dumps(base), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "valid MP4 ftyp signature"):
                build_blender_preview_handoff(root, "render_manifest.json", self.shots,
                                              template, preview_kind="camera")

    def test_blender_preview_manifest_can_supply_per_shot_control_video(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "camera.mp4"
            path.write_bytes(bytes([0, 0, 0, 24]) + b"ftypisom" + bytes([0, 0]))
            requests = build_video_requests(self.shots, control_video_map={
                "scene-01-shot-01": {"path": str(path), "mode": "rgb", "source": "blender_camera_animation_preview"}
            })
            self.assertEqual(requests[0].control_video_path, str(path))
            self.assertEqual(requests[0].control_video_mode, "rgb")
            self.assertEqual(requests[0].control_video_source, "blender_camera_animation_preview")

    def test_vace_preflight_is_read_only_and_checks_nodes_models_and_gpu(self):
        from generation.vace_preflight import inspect_vace_runtime
        from pathlib import Path
        template = json.loads((Path(__file__).resolve().parents[1] /
            "workflows" / "wan2.1_vace_1.3b_control_api.json").read_text(encoding="utf-8"))
        node_names = {node["class_type"] for node in template["workflow"].values()}
        info = {name: {"input": {"required": {}, "optional": {}, "hidden": {} }} for name in node_names}
        for node in template["workflow"].values():
            info[node["class_type"]]["input"]["required"].update(node["inputs"])
        responses = {
            "/system_stats": {"devices": [{"name": "Test GPU", "vram_total": 12000000000, "vram_free": 10000000000}]},
            "/object_info": info,
            "/models/diffusion_models": ["wan2.1_vace_1.3B_fp16.safetensors"],
            "/models/text_encoders": ["umt5_xxl_fp8_e4m3fn_scaled.safetensors"],
            "/models/vae": ["wan_2.1_vae.safetensors"],
        }
        with unittest.mock.patch("generation.vace_preflight._get_json",
                                 side_effect=lambda server, path, timeout: responses[path]):
            report = inspect_vace_runtime("http://comfy.test", template)
        self.assertTrue(report["ready_for_generation"])
        self.assertTrue(report["read_only"])
        self.assertIsNone(report["checks"]["upload"]["ok"])
        self.assertIn("Not tested", report["checks"]["upload"]["note"])

    def test_vace_da3_preflight_accepts_dynamic_combo_flattened_inputs(self):
        from generation.vace_preflight import inspect_vace_runtime
        from pathlib import Path
        template = json.loads((Path(__file__).resolve().parents[1] /
            "workflows" / "wan2.1_vace_1.3b_depth_control_api.json").read_text(encoding="utf-8"))
        node_names = {node["class_type"] for node in template["workflow"].values()}
        info = {name: {"input": {"required": {}, "optional": {}, "hidden": {}}} for name in node_names}
        for node in template["workflow"].values():
            node_type = node["class_type"]
            if node_type == "DA3Render":
                info[node_type]["input"]["required"].update({
                    "da3_geometry": (["DA3_GEOMETRY"], {}),
                    "output": ("COMFY_DYNAMICCOMBO_V3", {
                        "options": [{
                            "key": "depth",
                            "inputs": {
                                "required": {"normalization": ("STRING", {})},
                                "optional": {"apply_sky_clip": ("BOOLEAN", {})},
                            },
                        }],
                    }),
                })
            else:
                info[node_type]["input"]["required"].update({
                    key: ("STRING", {}) for key in node["inputs"]
                })
        responses = {
            "/system_stats": {"devices": [{"name": "Test GPU", "vram_total": 12000000000}]},
            "/object_info": info,
            "/models/diffusion_models": ["wan2.1_vace_1.3B_fp16.safetensors"],
            "/models/text_encoders": ["umt5_xxl_fp8_e4m3fn_scaled.safetensors"],
            "/models/vae": ["wan_2.1_vae.safetensors"],
            "/models/geometry_estimation": ["depth_anything_3_small.safetensors"],
        }
        with unittest.mock.patch("generation.vace_preflight._get_json",
                                 side_effect=lambda server, path, timeout: responses[path]):
            report = inspect_vace_runtime("http://comfy.test", template)
        self.assertTrue(report["checks"]["nodes"]["ok"])
        self.assertEqual(report["checks"]["nodes"]["details"]["DA3Render"]["unknown_template_inputs"], [])
        self.assertEqual(report["checks"]["nodes"]["details"]["DA3Render"]["missing_required_inputs"], [])
        self.assertTrue(report["checks"]["models"]["ok"])
        self.assertTrue(report["ready_for_generation"])
        self.assertTrue(report["read_only"])


    def test_vace_preflight_reports_missing_models_and_nodes(self):
        from generation.vace_preflight import inspect_vace_runtime
        from pathlib import Path
        template = json.loads((Path(__file__).resolve().parents[1] /
            "workflows" / "wan2.1_vace_1.3b_control_api.json").read_text(encoding="utf-8"))
        responses = {
            "/system_stats": {"devices": []},
            "/object_info": {},
            "/models/diffusion_models": [],
            "/models/text_encoders": [],
            "/models/vae": [],
        }
        with unittest.mock.patch("generation.vace_preflight._get_json",
                                 side_effect=lambda server, path, timeout: responses[path]):
            report = inspect_vace_runtime("http://comfy.test", template)
        self.assertFalse(report["ready_for_generation"])
        self.assertIn("WanVaceToVideo", report["checks"]["nodes"]["missing"])
        self.assertFalse(report["checks"]["models"]["ok"])

    def test_vace_native_comfyui_template_uses_video_to_frames_to_vace(self):
        from pathlib import Path
        template_path = Path(__file__).resolve().parents[1] / "workflows" / "wan2.1_vace_1.3b_control_api.json"
        template = json.loads(template_path.read_text(encoding="utf-8"))
        request = VideoGenerationRequest("vace-native", "project", "scene", "shot", "A test prompt",
            duration_seconds=2, width=832, height=480, fps=16, control_video_filename="blender-preview.mp4")
        bound = build_bound_workflow(template, request)
        self.assertEqual(bound["10"]["inputs"]["file"], "blender-preview.mp4")
        self.assertEqual(bound["11"]["inputs"]["video"], ["10", 0])
        self.assertEqual(bound["18"]["inputs"]["control_video"], ["11", 0])
        self.assertEqual(bound["18"]["inputs"]["length"], 33)
        self.assertEqual(bound["18"]["inputs"]["width"] % 16, 0)
        self.assertEqual(bound["18"]["inputs"]["height"] % 16, 0)

    def test_vace_video_control_workflow_validates_loader_connection(self):
        template = {
            "task": "vace-video-control",
            "workflow": {
                "10": {"class_type": "LoadVideo", "inputs": {"file": ""}},

                "11": {"class_type": "GetVideoComponents", "inputs": {"video": ["10", 0]}},
                "20": {"class_type": "WanVaceToVideo", "inputs": {"control_video": ["11", 0]}},
            },
            "bindings": {"control_video_filename": "10.inputs.file"},
            "video_control": {
                "loader": {"node_id": "10", "node_class": "LoadVideo", "filename_input": "file"},

                "frame_extractor": {"node_id": "11", "node_class": "GetVideoComponents", "input": "video"},
                "conditioning": {"node_id": "20", "node_class": "WanVaceToVideo", "input": "control_video"},
            },
        }
        request = VideoGenerationRequest("j", "p", "s", "sh", "prompt", control_video_filename="camera.mp4")
        workflow = build_bound_workflow(template, request)
        self.assertEqual(workflow["10"]["inputs"]["file"], "camera.mp4")

    def test_vace_adapter_uploads_blender_mp4_before_workflow_submission(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "camera.mp4"
            path.write_bytes(bytes([0, 0, 0, 24]) + b"ftypisom" + bytes([0, 0]))
            template = {
                "task": "vace-video-control",
                "workflow": {
                    "10": {"class_type": "LoadVideo", "inputs": {"file": ""}},

                    "11": {"class_type": "GetVideoComponents", "inputs": {"video": ["10", 0]}},
                    "20": {"class_type": "WanVaceToVideo", "inputs": {"control_video": ["11", 0]}},
                },
                "bindings": {"control_video_filename": "10.inputs.file"},
                "video_control": {
                    "loader": {"node_id": "10", "node_class": "LoadVideo", "filename_input": "file"},

                    "frame_extractor": {"node_id": "11", "node_class": "GetVideoComponents", "input": "video"},
                    "conditioning": {"node_id": "20", "node_class": "WanVaceToVideo", "input": "control_video"},
                },
            }
            adapter = ComfyUIWorkflowVideoAdapter(template)
            adapter._upload_control_video = Mock(return_value="camera.mp4")
            adapter._request = Mock(side_effect=[
                {"prompt_id": "vace-job"},
                {"vace-job": {"outputs": {"50": {"videos": [{"filename": "generated.mp4", "type": "output"}]}}}},
            ])
            result = adapter.generate(VideoGenerationRequest(
                "j", "p", "s", "sh", "prompt", control_video_path=str(path)))
            self.assertEqual(result.status, "succeeded")
            submitted = adapter._request.call_args_list[0].args[1]["prompt"]
            self.assertEqual(submitted["10"]["inputs"]["file"], "camera.mp4")
            adapter._upload_control_video.assert_called_once_with(str(path))

    def test_vace_rejects_disconnected_control_video(self):
        template = {
            "task": "vace-video-control",
            "workflow": {
                "10": {"class_type": "LoadVideo", "inputs": {"file": ""}},

                "11": {"class_type": "GetVideoComponents", "inputs": {"video": ["10", 0]}},
                "20": {"class_type": "WanVaceToVideo", "inputs": {"control_video": ["99", 0]}},
            },
            "bindings": {"control_video_filename": "10.inputs.file"},
            "video_control": {
                "loader": {"node_id": "10", "node_class": "LoadVideo", "filename_input": "file"},

                "frame_extractor": {"node_id": "11", "node_class": "GetVideoComponents", "input": "video"},
                "conditioning": {"node_id": "20", "node_class": "WanVaceToVideo", "input": "control_video"},
            },
        }
        with self.assertRaisesRegex(ValueError, "not connected"):
            build_bound_workflow(template, VideoGenerationRequest("j", "p", "s", "sh", "prompt",
                                                                    control_video_filename="camera.mp4"))

    def test_vace_depth_mode_requires_declared_preprocessor(self):
        template = {
            "task": "vace-video-control",
            "workflow": {
                "10": {"class_type": "LoadVideo", "inputs": {"file": ""}},

                "11": {"class_type": "GetVideoComponents", "inputs": {"video": ["10", 0]}},
                "20": {"class_type": "WanVaceToVideo", "inputs": {"control_video": ["11", 0]}},
            },
            "bindings": {"control_video_filename": "10.inputs.file"},
            "video_control": {
                "loader": {"node_id": "10", "node_class": "LoadVideo", "filename_input": "file"},

                "frame_extractor": {"node_id": "11", "node_class": "GetVideoComponents", "input": "video"},
                "conditioning": {"node_id": "20", "node_class": "WanVaceToVideo", "input": "control_video"},
            },
        }
        with self.assertRaisesRegex(ValueError, "requires a declared preprocessing node"):
            build_bound_workflow(template, VideoGenerationRequest("j", "p", "s", "sh", "prompt",
                                                                    control_video_filename="depth.mp4",
                                                                    control_video_mode="depth"))

    def test_builds_one_clip_per_shot(self):
        requests = build_video_requests(self.shots, reference_map={"mara": "mara-approved.png"})
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].shot_id, "scene-01-shot-01")
        self.assertEqual(requests[0].frame_count, 96)
        self.assertEqual(requests[0].reference_image_filename, "mara-approved.png")
        self.assertIn("tracking", requests[0].prompt)

    def test_related_shots_receive_same_repeatable_continuity_seed(self):
        shots = [dict(self.shots[0], shot_id="scene-01-shot-01"),
                 dict(self.shots[0], shot_id="scene-01-shot-02")]
        first = build_video_requests(shots)[0].seed
        second = build_video_requests(shots)[1].seed
        self.assertIsInstance(first, int)
        self.assertEqual(first, second)
        self.assertEqual(first, build_video_requests(shots)[0].seed)

    def test_different_continuity_groups_receive_different_seeds(self):
        other = dict(self.shots[0], shot_id="scene-02-shot-01", scene_id="scene-02")
        requests = build_video_requests(self.shots + [other])
        self.assertNotEqual(requests[0].seed, requests[1].seed)

    def test_explicit_shot_seed_overrides_continuity_seed(self):
        shot = dict(self.shots[0])
        shot["generation"] = dict(shot["generation"], seed=98765)
        request = build_video_requests([shot])[0]
        self.assertEqual(request.seed, 98765)

    def test_shot_keyframe_reference_takes_priority(self):
        requests = build_video_requests(self.shots, reference_map={"mara": "mara.png"},
                                        shot_reference_map={"scene-01-shot-01": "shot-keyframe.png"})
        self.assertEqual(requests[0].reference_image_filename, "shot-keyframe.png")

    def test_mock_is_explicitly_simulated(self):
        manifest = run_video_generation(self.shots, MockVideoAdapter())
        self.assertEqual(manifest["simulated_count"], 1)
        self.assertEqual(manifest["results"][0]["status"], "simulated")
        self.assertIsNone(manifest["results"][0]["output_uri"])

    def test_rejects_duplicate_shot_ids(self):
        with self.assertRaises(ValueError):
            build_video_requests(self.shots + self.shots)

    def test_validates_duration_and_reference_filename(self):
        with self.assertRaises(ValueError):
            VideoGenerationRequest("j", "p", "s", "sh", "prompt", duration_seconds=0).validate()
        with self.assertRaises(ValueError):
            VideoGenerationRequest("j", "p", "s", "sh", "prompt",
                                   reference_image_filename="../secret.png").validate()

    def test_workflow_binding_updates_exact_nodes(self):
        template = {
            "workflow": {"12": {"inputs": {"text": "old", "seed": 0, "frames": 1}}},
            "bindings": {"prompt": "12.inputs.text", "seed": "12.inputs.seed", "frames": "12.inputs.frames"},
        }
        request = VideoGenerationRequest("j", "p", "s", "sh", "new prompt",
                                          duration_seconds=2, fps=12, seed=99)
        workflow = build_bound_workflow(template, request)
        self.assertEqual(workflow["12"]["inputs"]["text"], "new prompt")
        self.assertEqual(workflow["12"]["inputs"]["seed"], 99)
        self.assertEqual(workflow["12"]["inputs"]["frames"], 24)
        self.assertEqual(template["workflow"]["12"]["inputs"]["text"], "old")

    def test_workflow_binding_receives_transferred_shot_reference(self):
        template = {"workflow": {"7": {"inputs": {"image": ""}}},
                    "bindings": {"reference_image_filename": "7.inputs.image"}}
        request = VideoGenerationRequest("j", "p", "s", "sh", "prompt",
                                         reference_image_filename="shot-01.png")
        workflow = build_bound_workflow(template, request)
        self.assertEqual(workflow["7"]["inputs"]["image"], "shot-01.png")

    def test_i2v_reference_validation_uses_template_declared_topology(self):
        template = {
            "task": "image-to-video",
            "frame_count_constraint": {"multiple": 4, "offset": 1},
            "frame_count_constraint": {"multiple": 4, "offset": 1},
            "workflow": {
                "7": {"class_type": "LoadImage", "inputs": {"image": ""}},
                "8": {"class_type": "SVDImageToVideo", "inputs": {"init_image": ["7", 0]}},
            },
            "bindings": {"reference_image_filename": "7.inputs.image"},
            "reference_conditioning": {"workflow_input": {
                "node_class": "SVDImageToVideo", "input": "init_image", "output_index": 0,
            }},
        }
        request = VideoGenerationRequest("j", "p", "s", "sh", "prompt",
                                         reference_image_filename="reference.png")
        result = build_bound_workflow(template, request)
        self.assertEqual(result["7"]["inputs"]["image"], "reference.png")

    def test_i2v_reference_validation_rejects_disconnected_declared_input(self):
        template = {
            "task": "image-to-video",
            "workflow": {
                "7": {"class_type": "LoadImage", "inputs": {"image": ""}},
                "8": {"class_type": "SVDImageToVideo", "inputs": {"init_image": ["9", 0]}},
            },
            "bindings": {"reference_image_filename": "7.inputs.image"},
            "reference_conditioning": {"workflow_input": {
                "node_class": "SVDImageToVideo", "input": "init_image", "output_index": 0,
            }},
        }
        request = VideoGenerationRequest("j", "p", "s", "sh", "prompt",
                                         reference_image_filename="reference.png")
        with self.assertRaisesRegex(ValueError, "not connected"):
            build_bound_workflow(template, request)

    def test_rejects_unknown_binding(self):
        with self.assertRaises(ValueError):
            build_bound_workflow({"workflow": {"1": {"inputs": {"x": 1}}},
                                  "bindings": {"bad": "1.inputs.x"}},
                                 VideoGenerationRequest("j", "p", "s", "sh", "prompt"))

    def test_comfyui_adapter_submission_and_video_result(self):
        template = {"model_name": "test-video-model", "workflow": {"1": {"inputs": {"text": ""}}},
                    "bindings": {"prompt": "1.inputs.text"}}
        adapter = ComfyUIWorkflowVideoAdapter(template, timeout=2, poll_interval=0.01)
        adapter._request = Mock(side_effect=[
            {"prompt_id": "p-123"},
            {"p-123": {"outputs": {"99": {"videos": [{"filename": "clip.mp4", "subfolder": "clips", "type": "output"}]}}}},
        ])
        request = VideoGenerationRequest(
            "j", "p", "s", "sh", "prompt",
            reference_asset_ids=("character-ref", "environment-ref"),
            reference_image_filename="character.png",
            reference_image_asset_id="character-ref")
        result = adapter.generate(request)
        self.assertEqual(result.status, "succeeded")
        self.assertIn("clip.mp4", result.output_uri)
        self.assertEqual(result.model_name, "test-video-model")
        submission = adapter._request.call_args_list[0].args[1]
        self.assertEqual(submission["extra_data"]["reference_asset_ids"],
                         ["character-ref", "environment-ref"])
        self.assertEqual(submission["extra_data"]["selected_reference_asset_id"],
                         "character-ref")

    def test_comfyui_adapter_never_accepts_still_image_as_video(self):
        template = {"workflow": {"1": {"inputs": {"text": ""}}},
                    "bindings": {"prompt": "1.inputs.text"}}
        adapter = ComfyUIWorkflowVideoAdapter(template, timeout=0.02, poll_interval=0.001)
        adapter._request = Mock(side_effect=[
            {"prompt_id": "image-only"},
            {"image-only": {"outputs": {"7": {"images": [
                {"filename": "keyframe.png", "type": "output"}]}}}},
        ] + [{"image-only": {"outputs": {"7": {"images": [
            {"filename": "keyframe.png", "type": "output"}]}}}}] * 100)
        with self.assertRaisesRegex(VideoGenerationError, "Timed out"):
            adapter.generate(VideoGenerationRequest("j", "p", "s", "sh", "prompt"))

    def test_comfyui_adapter_waits_for_completion_before_accepting_video_output(self):
        template = {"workflow": {"1": {"inputs": {"text": ""}}},
                    "bindings": {"prompt": "1.inputs.text"}}
        adapter = ComfyUIWorkflowVideoAdapter(template, timeout=2, poll_interval=0.001)
        adapter._request = Mock(side_effect=[
            {"prompt_id": "still-running"},
            {"still-running": {
                "status": {"status_str": "running", "completed": False},
                "outputs": {"50": {"videos": [{"filename": "partial.mp4", "type": "output"}]}}
            }},
            {"still-running": {
                "status": {"status_str": "success", "completed": True},
                "outputs": {"50": {"videos": [{"filename": "final.mp4", "type": "output"}]}}
            }},
        ])
        result = adapter.generate(VideoGenerationRequest("j", "p", "s", "sh", "prompt"))
        self.assertEqual(result.status, "succeeded")
        self.assertIn("final.mp4", result.output_uri)
        self.assertNotIn("partial.mp4", result.output_uri)
        self.assertEqual(adapter._request.call_count, 3)

    def test_comfyui_adapter_rejects_partial_video_output_when_execution_failed(self):
        template = {"workflow": {"1": {"inputs": {"text": ""}}},
                    "bindings": {"prompt": "1.inputs.text"}}
        adapter = ComfyUIWorkflowVideoAdapter(template, timeout=2, poll_interval=0.01)
        adapter._request = Mock(side_effect=[
            {"prompt_id": "failed-with-partial-output"},
            {"failed-with-partial-output": {
                "status": {"status_str": "error", "messages": [["execution_error", {"exception_message": "CUDA out of memory"}]]},
                "outputs": {"50": {"videos": [{"filename": "partial.mp4", "type": "output"}]}}
            }},
        ])
        with self.assertRaisesRegex(VideoGenerationError, "CUDA out of memory"):
            adapter.generate(VideoGenerationRequest("j", "p", "s", "sh", "prompt"))

    def test_comfyui_adapter_fails_without_prompt_id(self):
        template = {"workflow": {"1": {"inputs": {"text": ""}}}, "bindings": {"prompt": "1.inputs.text"}}
        adapter = ComfyUIWorkflowVideoAdapter(template)
        adapter._request = Mock(return_value={"error": "invalid workflow"})
        with self.assertRaises(VideoGenerationError):
            adapter.generate(VideoGenerationRequest("j", "p", "s", "sh", "prompt"))


    def test_hunyuan15_quality_profile_binds_steps_cfg_and_flow_shift(self):
        template = {
            "task": "image-to-video",
            "workflow": {
                "1": {"class_type": "LoadImage", "inputs": {"image": ""}},
                "2": {"class_type": "HunyuanVideo15ImageToVideo", "inputs": {
                    "start_image": ["1", 0], "width": 848, "height": 480, "length": 32}},
                "3": {"class_type": "BasicScheduler", "inputs": {"steps": 8}},
                "4": {"class_type": "CFGGuider", "inputs": {"cfg": 1}},
                "5": {"class_type": "ModelSamplingSD3", "inputs": {"shift": 7}},
            },
            "frame_count_constraint": {"multiple": 4, "offset": 1},
            "bindings": {
                "reference_image_filename": "1.inputs.image",
                "width": "2.inputs.width", "height": "2.inputs.height",
                "frames": "2.inputs.length", "steps": "3.inputs.steps",
                "cfg": "4.inputs.cfg", "flow_shift": "5.inputs.shift",
            },
            "reference_conditioning": {"workflow_input": {
                "node_class": "HunyuanVideo15ImageToVideo", "input": "start_image", "output_index": 0}},
            "quality_profiles": {
                "balanced": {"width": 848, "height": 480, "fps": 24, "steps": 8,
                             "cfg": 1, "flow_shift": 7, "max_frames": 33},
                "maximum": {"width": 848, "height": 480, "fps": 24, "steps": 12,
                            "cfg": 1, "flow_shift": 7, "max_frames": 33},
            },
        }
        request = VideoGenerationRequest("j", "p", "s", "sh", "prompt",
            duration_seconds=1.333, width=848, height=480, fps=24,
            reference_image_filename="start.png")
        balanced = build_bound_workflow(template, request)
        self.assertEqual(balanced["2"]["inputs"]["length"], 33)
        self.assertEqual(balanced["3"]["inputs"]["steps"], 8)
        self.assertEqual(balanced["4"]["inputs"]["cfg"], 1)
        self.assertEqual(balanced["5"]["inputs"]["shift"], 7)
        maximum_request = VideoGenerationRequest("j", "p", "s", "sh", "prompt",
            duration_seconds=1.333, width=848, height=480, fps=24,
            reference_image_filename="start.png", quality_mode="maximum")
        maximum = build_bound_workflow(template, maximum_request)
        self.assertEqual(maximum["3"]["inputs"]["steps"], 12)
        self.assertEqual(maximum["4"]["inputs"]["cfg"], 1)
        self.assertEqual(maximum["5"]["inputs"]["shift"], 7)


    def test_direct_ai_shots_do_not_require_blender_control_previews(self):
        self.assertEqual(_validate_required_blender_controls(self.shots, {}), {})

    def test_3d_routed_shots_require_a_validated_control_preview(self):
        shots = [{**self.shots[0], "production_requirements": {"requires_precise_3d_geometry": True}}]
        with self.assertRaisesRegex(ValueError, "missing validated Blender control previews"):
            _validate_required_blender_controls(shots, {})
        controls = {"scene-01-shot-01": {"path": "/tmp/validated.mp4", "mode": "depth"}}
        self.assertEqual(_validate_required_blender_controls(shots, controls), controls)

if __name__ == "__main__":
    unittest.main()
