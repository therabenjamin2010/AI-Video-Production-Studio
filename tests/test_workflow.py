import unittest
import tempfile
import json
from pathlib import Path
from production.workflow import build_workflow
from production.orchestrator import create_state, run_ready_stages


class IntegratedWorkflowTests(unittest.TestCase):
    def test_builds_dependency_ordered_workflow_with_gates(self):
        workflow = build_workflow({"project_id": "film-1", "screenplay": "script.fountain",
            "approved_voice_cast": "approved_cast.json", "audio_asset_catalog": "audio_catalog.json",
            "backends": {"image": "comfyui", "video": "comfyui-workflow", "tts": "piper"},
            "image_checkpoint": "local.safetensors", "video_workflow_template": "wan-workflow.json"})
        ids = [stage["id"] for stage in workflow["stages"]]
        self.assertIn("creative_approval", ids)
        self.assertIn("reference_bridge", ids)
        self.assertIn("reference_approval", ids)
        self.assertIn("shot_reference_bridge", ids)
        self.assertIn("resource_plan", ids)
        self.assertIn("threejs_runtime_preflight", ids)
        self.assertIn("scene_continuity", ids)
        self.assertIn("video_generation_approval", ids)
        self.assertIn("video_approval", ids)
        self.assertIn("scene_continuity_qc", ids)
        self.assertIn("film_assembly", ids)
        self.assertEqual(workflow["aspect_ratio"]["label"], "Landscape (16:9)")
        video_command = {stage["id"]: stage for stage in workflow["stages"]}["video_clips"]["command"]
        self.assertEqual(video_command[video_command.index("--quality-mode") + 1], "balanced")
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        self.assertIn("shot_visual_qc", stages["video_clips"]["depends_on"])
        self.assertIn("resource_plan", stages["video_clips"]["depends_on"])
        self.assertIn("threejs_runtime_preflight", stages["video_clips"]["depends_on"])
        self.assertIn("scene_continuity", stages["video_clips"]["depends_on"])
        self.assertIn("video_generation_approval", stages["video_clips"]["depends_on"])
        self.assertIn("threejs_runtime_preflight", stages["video_generation_approval"]["depends_on"])
        self.assertEqual(stages["video_generation_approval"]["approval_file"], "approvals/video-generation.json")
        self.assertEqual(stages["video_generation_approval"]["approval_fingerprint_inputs"],
                         ["build/resource_plan.json", "build/shot_visual_qc_report.json", "build/threejs_runtime_preflight.json", "build/scene_continuity_manifest.json"])
        self.assertIn("scene_continuity_qc", stages["video_approval"]["depends_on"])
        self.assertIn("shot_repair_plan", stages)
        self.assertIn("shot_repair_plan", stages["video_approval"]["depends_on"])
        self.assertIn("build/shot_repair_plan.json", stages["video_approval"]["inputs"])
        self.assertIn("--fail-on-blocked", stages["shot_repair_plan"]["command"])
        self.assertNotIn("--fail-on-blocked", stages["scene_continuity_qc"]["command"])
        self.assertIn("build/scene_continuity_qc_report.json", stages["video_approval"]["inputs"])
        self.assertIn("video_qc", stages["scene_continuity_qc"]["depends_on"])
        self.assertIn("video_analysis_manifest", stages["scene_continuity_qc"]["depends_on"])
        self.assertIn("build/scene_continuity_manifest.json", stages["scene_continuity_qc"]["inputs"])
        self.assertEqual(stages["film_assembly"]["depends_on"], ["video_approval", "audio_approval"])

    def test_scene_continuity_qc_wires_optional_pixel_analysis_reports(self):
        workflow = build_workflow({
            "project_id": "film-vision", "screenplay": "script.fountain",
            "backends": {"image": "comfyui", "video": "comfyui-workflow"},
            "image_checkpoint": "local.safetensors", "video_workflow_template": "wan-workflow.json",
            "enable_temporal_qc": True, "video_understanding_checkpoint": "openclip-local.pt",
            "face_identity_input": "face-input.json", "yunet_model": "yunet.onnx",
            "face_embedder_module": "local_face_embedder",
            "region_consistency_report": "build/region-report.json",
            "film_continuity_report": "build/film-report.json", "character_detections": "build/detections.json",
        })
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        command = stages["scene_continuity_qc"]["command"]
        for option in ("--temporal-report", "--semantic-report", "--face-report",
                       "--region-report", "--film-report", "--tracking-report"):
            self.assertIn(option, command)
        self.assertIn("temporal_qc", stages["scene_continuity_qc"]["depends_on"])
        self.assertIn("semantic_video_qc", stages["scene_continuity_qc"]["depends_on"])
        self.assertIn("face_identity_qc", stages["scene_continuity_qc"]["depends_on"])
        self.assertIn("character_tracking_qc", stages["scene_continuity_qc"]["depends_on"])
        self.assertIn("scene_continuity_qc", stages["video_approval"]["depends_on"])

    def test_region_and_film_continuity_adapters_are_executable_workflow_stages(self):
        workflow = build_workflow({
            "project_id": "film-region", "screenplay": "script.fountain",
            "region_consistency_input": "region-input.json",
            "region_feature_provider_module": "local_region_adapter",
            "region_feature_provider_factory": "create_provider",
            "film_continuity_input": "film-observations.json",
        })
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        region = stages["region_consistency_qc"]["command"]
        self.assertIn("quality.region_consistency", region)
        self.assertEqual(region[region.index("--provider-module") + 1], "local_region_adapter")
        self.assertIn("film_continuity_qc", stages)
        self.assertIn("quality.film_continuity", stages["film_continuity_qc"]["command"])
        qc = stages["scene_continuity_qc"]["command"]
        self.assertIn("--region-report", qc)
        self.assertIn("--film-report", qc)
        self.assertIn("region_consistency_qc", stages["scene_continuity_qc"]["depends_on"])
        self.assertIn("film_continuity_qc", stages["scene_continuity_qc"]["depends_on"])

    def test_blender_vace_handoff_is_opt_in_and_has_two_fingerprint_bound_approval_gates(self):
        workflow = build_workflow({
            "project_id": "film-vace", "screenplay": "script.fountain",
            "backends": {"image": "comfyui", "video": "comfyui-workflow"},
            "image_checkpoint": "local.safetensors",
            "video_workflow_template": "workflows/wan2.1_vace_1.3b_depth_control_api.json",
            "blender_preview_manifest": "build/three-d/film-vace/renders/render_manifest.json",
            "blender_preview_kind": "character", "control_video_mode": "depth",
        })
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        resource = stages["resource_plan"]["command"]
        self.assertNotIn("--include-blender-reference-stills", resource)
        self.assertIn("--asset-registry", resource)
        self.assertIn("build/three-d/film-vace/assets.json", resource)
        self.assertEqual(resource[resource.index("--blender-preview-kind") + 1], "character")
        self.assertEqual(resource[resource.index("--control-video-mode") + 1], "depth")
        preview = stages["blender_preview_approval"]
        self.assertEqual(preview["approval_fingerprint_inputs"], [
            "build/three-d/film-vace/renders/render_manifest.json",
            "build/storyboard/shots.json",
            "build/resource_plan.json",
        ])
        self.assertIn("resource_plan", preview["depends_on"])
        self.assertIn("blender_preview_approval", stages["video_generation_approval"]["depends_on"])
        self.assertIn("build/three-d/film-vace/renders/render_manifest.json",
                      stages["video_generation_approval"]["approval_fingerprint_inputs"])
        command = stages["video_clips"]["command"]
        self.assertEqual(command[command.index("--blender-preview-manifest") + 1],
                         "build/three-d/film-vace/renders/render_manifest.json")
        self.assertEqual(command[command.index("--blender-preview-kind") + 1], "character")
        self.assertEqual(command[command.index("--control-video-mode") + 1], "depth")
        self.assertIn("build/three-d/film-vace/renders/render_manifest.json",
                      stages["video_clips"]["inputs"])

    def test_workflow_exposes_parallel_device_isolation_only_when_confirmed(self):
        base = {"project_id": "parallel-film", "screenplay": "script.fountain",
                "backends": {"image": "comfyui", "video": "comfyui-workflow"},
                "image_checkpoint": "local.safetensors", "video_workflow_template": "wan-workflow.json"}
        command = next(stage for stage in build_workflow(base)["stages"]
                       if stage["id"] == "resource_plan")["command"]
        self.assertNotIn("--parallel-device-isolation", command)
        enabled = build_workflow({**base, "parallel_device_isolation": True})
        enabled_command = next(stage for stage in enabled["stages"]
                               if stage["id"] == "resource_plan")["command"]
        self.assertIn("--parallel-device-isolation", enabled_command)
        with self.assertRaisesRegex(ValueError, "parallel_device_isolation must be boolean"):
            build_workflow({**base, "parallel_device_isolation": "yes"})

    def test_blender_handoff_rejects_non_vace_template_and_unsafe_manifest_path(self):
        base = {
            "project_id": "film-vace", "screenplay": "script.fountain",
            "backends": {"image": "comfyui", "video": "comfyui-workflow"},
            "image_checkpoint": "local.safetensors",
            "video_workflow_template": "workflows/wan2.1_vace_1.3b_depth_control_api.json",
        }
        with self.assertRaisesRegex(ValueError, "readable VACE workflow template"):
            build_workflow({**base, "video_workflow_template": "missing/non-vace-workflow.json",
                            "blender_preview_manifest": "build/render_manifest.json"})
        with self.assertRaisesRegex(ValueError, "must stay inside the project directory"):
            build_workflow({**base, "blender_preview_manifest": "../outside/render_manifest.json"})

    def test_selected_video_quality_mode_reaches_integrated_video_runner(self):
        workflow = build_workflow({"project_id": "film-1", "screenplay": "script.fountain",
            "video_quality_mode": "maximum", "backends": {"image": "comfyui", "video": "comfyui-workflow"},
            "image_checkpoint": "local.safetensors", "video_workflow_template": "wan-workflow.json"})
        command = {stage["id"]: stage for stage in workflow["stages"]}["video_clips"]["command"]
        self.assertEqual(command[command.index("--quality-mode") + 1], "maximum")
        self.assertEqual(workflow["video_quality_mode"], "maximum")

    def test_invalid_video_quality_mode_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "video_quality_mode must be balanced or maximum"):
            build_workflow({"project_id": "film-1", "screenplay": "script.fountain", "video_quality_mode": "ultra"})

    def test_missing_model_configuration_does_not_fake_real_command(self):
        workflow = build_workflow({"project_id": "film-1", "screenplay": "script.fountain",
            "backends": {"image": "comfyui", "video": "comfyui-workflow"}})
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        self.assertIsNone(stages["reference_images"]["command"])
        self.assertIsNone(stages["video_clips"]["command"])
        self.assertIsNone(stages["film_assembly"]["command"])

    def test_mock_pipeline_does_not_offer_fake_film_assembly(self):
        workflow = build_workflow({"project_id": "film-1", "screenplay": "script.fountain"})
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        self.assertIsNone(stages["film_assembly"]["command"])
        self.assertIn("resource_plan", stages["video_clips"]["depends_on"])
        self.assertNotIn("video_generation_approval", stages)
        self.assertEqual(stages["reference_images"]["command"][5], "mock")

    def test_custom_visual_style_is_passed_to_storyboard_command(self):
        workflow = build_workflow({"project_id": "p", "screenplay": "s", "visual_style": "custom",
                                   "custom_style_description": "Watercolor and ink", "shots_per_scene": 3})
        command = {stage["id"]: stage for stage in workflow["stages"]}["storyboard"]["command"]
        self.assertIn("--custom-style-description", command)
        self.assertIn("Watercolor and ink", command)
        self.assertIn("3", command)

    def test_voice_catalog_adds_explicit_cast_approval_stage(self):
        workflow = build_workflow({"project_id": "p", "screenplay": "s", "voice_catalog": "voices.json"})
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        self.assertIn("voice_cast_recommendations", stages)
        self.assertIn("voice_cast_approval", stages)
        self.assertEqual(stages["voice_synthesis"]["depends_on"], ["voice_cast_approval"])
        self.assertEqual(stages["voice_cast_approval"]["approval_file"], "approvals/voice-cast.json")

    def test_audio_engines_are_connected_with_isolated_moss_python_and_fp16(self):
        workflow = build_workflow({
            "project_id": "audio-real", "screenplay": "script.fountain",
            "voice_catalog": "audio/piper_voice_catalog.json",
            "audio_asset_catalog": "audio/audio_catalog.json",
            "generate_missing_audio": True,
            "moss_python": ".venvs/moss/bin/python",
            "sfx_dtype": "float16",
            "backends": {"tts": "piper"}
        })
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        self.assertIn("voice_cast_approval", stages)
        self.assertIn("voice_cast_approval", stages["voice_synthesis"]["depends_on"])
        self.assertEqual(stages["voice_synthesis"]["command"][stages["voice_synthesis"]["command"].index("--backend") + 1], "piper")
        sound = stages["sound_generation"]["command"]
        self.assertEqual(sound[0], ".venvs/moss/bin/python")
        self.assertEqual(sound[sound.index("--dtype") + 1], "float16")
        self.assertNotIn("--allow-acestep-model-download", sound)
        self.assertEqual(stages["audio_timeline"]["depends_on"], ["voice_synthesis", "sound_generation"])
        opted_in = build_workflow({
            "project_id": "audio-real-opt-in", "screenplay": "script.fountain",
            "generate_missing_audio": True, "allow_acestep_model_download": True,
            "moss_python": ".venvs/moss/bin/python", "backends": {"tts": "piper"}
        })
        opted_in_sound = next(stage for stage in opted_in["stages"] if stage["id"] == "sound_generation")["command"]
        self.assertIn("--allow-acestep-model-download", opted_in_sound)
        self.assertIn("audio_approval", stages)
        self.assertIn("audio_approval", stages["film_assembly"]["depends_on"])

    def test_mock_pipeline_runs_connected_stages_until_human_gate(self):
        repository_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            approval = root / "approvals" / "creative.json"
            approval.parent.mkdir(parents=True)
            approval.write_text(json.dumps({"approved": True}))
            workflow = build_workflow({
                "project_id": "integration-smoke",
                "title": "Integration Smoke Test",
                "screenplay": str(repository_root / "examples/sample-screenplay.fountain"),
                "output_dir": str(root / "build"),
                "creative_approval_file": str(approval),
                "backends": {"image": "mock", "video": "mock", "tts": "mock"}
            })
            state = run_ready_stages(workflow, create_state(workflow, repository_root), repository_root)
            self.assertEqual(state["stages"]["storyboard"]["status"], "completed")
            self.assertEqual(state["stages"]["reference_images"]["status"], "completed")
            self.assertEqual(state["stages"]["reference_bridge"]["status"], "completed", state["stages"]["reference_bridge"].get("error"))
            self.assertEqual(state["stages"]["shot_keyframes"]["status"], "completed")
            self.assertEqual(state["stages"]["shot_reference_bridge"]["status"], "completed")
            self.assertEqual(state["stages"]["shot_visual_qc"]["status"], "completed")
            self.assertEqual(state["stages"]["video_clips"]["status"], "completed")
            self.assertEqual(state["stages"]["video_review"]["status"], "completed")
            self.assertEqual(state["stages"]["video_approval"]["status"], "awaiting_approval", state["stages"].get("scene_continuity_qc"))
            manifest = json.loads((root / "build/video_manifest.json").read_text())
            self.assertEqual(manifest["simulated_count"], manifest["request_count"])
            self.assertTrue(all(item["status"] == "simulated" for item in manifest["results"]))

    def test_optional_video_qc_engines_are_wired_when_configured(self):
        workflow = build_workflow({"project_id": "p", "screenplay": "s",
            "enable_temporal_qc": True, "video_understanding_checkpoint": "openclip.pt",
            "character_detections": "detections.json", "face_identity_input": "faces.json",
            "yunet_model": "yunet.onnx", "face_embedder_module": "local_face_embedder",
            "semantic_visual_input": "visual_comparison.json", "openclip_checkpoint": "openclip.pt"})
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        for stage_id in ("temporal_qc", "semantic_video_qc", "character_tracking_qc",
                         "face_identity_qc", "semantic_visual_qc"):
            self.assertIn(stage_id, stages)
            self.assertIn(stage_id, stages["video_approval"]["depends_on"])

    def test_video_assembly_uses_localized_manifest(self):
        workflow = build_workflow({"project_id": "p", "screenplay": "s",
            "backends": {"image": "comfyui", "video": "comfyui-workflow"},
            "image_checkpoint": "base.safetensors", "video_workflow_template": "wan.json"})
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        self.assertTrue(any(item.endswith("video_manifest_local.json") for item in stages["film_assembly"]["command"]))

    def test_real_video_requires_real_reference_image_backend(self):
        with self.assertRaisesRegex(ValueError, "requires ComfyUI image references"):
            build_workflow({"project_id": "p", "screenplay": "s",
                            "backends": {"image": "mock", "video": "comfyui-workflow"}})

    def test_selected_aspect_ratio_reaches_generation_and_assembly(self):
        workflow = build_workflow({"project_id": "portrait", "screenplay": "s",
            "aspect_ratio": "9:16", "backends": {"image": "comfyui", "video": "comfyui-workflow"},
            "image_checkpoint": "base.safetensors", "video_workflow_template": "wan.json"})
        stages = {stage["id"]: stage for stage in workflow["stages"]}
        keyframe = stages["shot_keyframes"]["command"]
        video = stages["video_clips"]["command"]
        assembly = stages["film_assembly"]["command"]
        self.assertEqual(keyframe[keyframe.index("--width") + 1], "576")
        self.assertEqual(keyframe[keyframe.index("--height") + 1], "1024")
        self.assertLess(int(video[video.index("--width") + 1]), int(video[video.index("--height") + 1]))
        self.assertEqual(assembly[assembly.index("--width") + 1], "1080")
        self.assertEqual(assembly[assembly.index("--height") + 1], "1920")

    def test_invalid_backend_rejected(self):
        with self.assertRaises(ValueError):
            build_workflow({"project_id": "p", "screenplay": "s",
                            "backends": {"video": "cloud-paid-api"}})


    def test_project_routing_override_file_is_passed_into_storyboard_stage(self):
        workflow = build_workflow({
            "project_id": "film-1", "screenplay": "script.fountain",
            "production_routing_overrides": "config/shot-routing.json",
        })
        storyboard = next(stage for stage in workflow["stages"] if stage["id"] == "storyboard")
        self.assertIn("--routing-overrides", storyboard["command"])
        self.assertEqual(storyboard["command"][storyboard["command"].index("--routing-overrides") + 1],
                         "config/shot-routing.json")
        self.assertIn("config/shot-routing.json", storyboard["inputs"])

if __name__ == "__main__":
    unittest.main()
