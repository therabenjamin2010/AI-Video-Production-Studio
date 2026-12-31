import json
import tempfile
import unittest
from pathlib import Path

from studio_ui.server import approve_stage, build_shot_corrections, project_status, save_project, release_qc_snapshot, load_sample_project, load_offline_demo_storyboard, load_project_preset


class StudioUiServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()


    def test_offline_demo_storyboard_preview_is_served_only_from_expected_project_path(self):
        from pathlib import Path
        with self.assertRaisesRegex(FileNotFoundError, "Run the offline demo first"):
            load_offline_demo_storyboard(self.root)
        preview = self.root / "build/offline-demo/storyboard"
        preview.mkdir(parents=True)
        (preview / "storyboard_preview.html").write_text("<h1>SIMULATION ONLY</h1>", encoding="utf-8")
        result = load_offline_demo_storyboard(self.root)
        self.assertIn("SIMULATION ONLY", result["html"])
        self.assertEqual(result["path"], "build/offline-demo/storyboard/storyboard_preview.html")

    def payload(self):
        return {
            "config": {
                "project_id": "ui-test-film",
                "title": "UI Test Film",
                "screenplay": "projects/ui-test-film/screenplay.fountain",
                "output_dir": "build/ui-test-film",
                "visual_style": "balanced_hybrid",
                "backends": {"image": "mock", "video": "mock", "tts": "mock"},
                "creative_approval_file": "approvals/ui-test-creative.json",
            },
            "screenplay_text": "INT. TEST ROOM - DAY\n\nA person enters.\n",
        }

    def test_browser_interface_exposes_final_audio_render_and_playback_controls(self):
        html = (Path(__file__).resolve().parents[1] / "studio_ui/static/index.html").read_text(encoding="utf-8")
        server = (Path(__file__).resolve().parents[1] / "studio_ui/server.py").read_text(encoding="utf-8")
        self.assertIn('id="renderFinalAudio"', html)
        self.assertIn('id="finalAudioOutputPath"', html)
        self.assertIn('/api/scene-to-shot/audio/render', html)
        self.assertIn('id="finalAudioPlayerHost"', html)
        self.assertIn('id="assemblyPreviewHost"', html)
        self.assertIn('video.src="/api/media?path="+encodeURIComponent(d.output_file)', html)
        self.assertIn('route == "/api/scene-to-shot/audio/render"', server)
        self.assertIn("render_audio_package", server)
        self.assertIn('route == "/api/generation/export-kaggle-video-batch"', server)
        self.assertIn("export_kaggle_video_batch", server)
        self.assertIn('id="exportKaggleVideoBatch"', html)
        self.assertIn('id="kaggleVideoBatchStatus"', html)
        self.assertIn('api("/api/generation/export-kaggle-video-batch"', html)
        self.assertIn('link.href="/api/media?path="+encodeURIComponent(d.output_path)', html)
        self.assertIn('/api/media?path=', html)
        self.assertIn('id="assemblyApprovalFile"', html)
        self.assertIn('let assemblyApprovalFile=""', html)
        self.assertIn('assemblyApprovalFile||el("assemblyApprovalFile").value.trim()', html)
        self.assertNotIn('prompt("Paste the exact approval file path', html)

    def test_project_preset_loader_returns_only_allowlisted_profile(self):
        presets = self.root / "examples" / "presets"
        presets.mkdir(parents=True)
        config = {"project_id": "cook-test", "aspect_ratio": "9:16",
                  "default_scene_seconds": 6, "visual_style": "custom",
                  "custom_style_description": "Natural smartphone kitchen footage",
                  "backends": {"image": "mock", "video": "mock", "tts": "mock"}}
        (presets / "cooking-shorts.json").write_text(json.dumps(config), encoding="utf-8")
        result = load_project_preset(self.root, "cooking-shorts")
        self.assertEqual(result["config"]["aspect_ratio"], "9:16")
        self.assertEqual(result["config"]["default_scene_seconds"], 6)
        self.assertIn("message", result)
        with self.assertRaisesRegex(ValueError, "unknown production preset"):
            load_project_preset(self.root, "../outside")

    def test_dashboard_exposes_read_only_vace_runtime_preflight(self):
        html = (Path(__file__).resolve().parents[1] / "studio_ui/static/index.html").read_text(encoding="utf-8")
        server = (Path(__file__).resolve().parents[1] / "studio_ui/server.py").read_text(encoding="utf-8")
        self.assertIn('id="runVacePreflight"', html)
        self.assertIn('id="vaceWorkflowTemplate"', html)
        self.assertIn('/api/comfyui/vace-runtime-preflight', html)
        self.assertIn('route == "/api/comfyui/vace-runtime-preflight"', server)
        self.assertIn("inspect_vace_runtime", server)
        self.assertIn("parsed_server.hostname not in", server)

    def test_dashboard_exposes_production_profile_loader(self):
        html = (Path(__file__).resolve().parents[1] / "studio_ui/static/index.html").read_text(encoding="utf-8")
        server = (Path(__file__).resolve().parents[1] / "studio_ui/server.py").read_text(encoding="utf-8")
        self.assertIn('id="productionPreset"', html)
        self.assertIn('id="loadProductionPreset"', html)
        self.assertIn('id="defaultSceneSeconds"', html)
        self.assertIn('id="shotsPerScene"', html)
        self.assertIn('id="projectFps"', html)
        self.assertIn('id="customStyleDescription"', html)
        self.assertIn('fps:Number(el("projectFps").value||24)', html)
        self.assertIn('api("/api/project-presets?id="+encodeURIComponent(id))', html)
        self.assertIn('route == "/api/project-presets"', server)
        self.assertIn("load_project_preset", server)
        self.assertIn('<option value="custom">Custom style (profile)</option>', html)

    def test_load_sample_project_returns_bundled_config_and_screenplay_without_writing(self):
        examples = self.root / "examples"
        examples.mkdir()
        (examples / "integrated-project.template.json").write_text(json.dumps({
            "project_id": "starter-film", "title": "Starter Film",
            "screenplay": "examples/sample-screenplay.fountain",
            "backends": {"image": "mock", "video": "mock", "tts": "mock"}
        }), encoding="utf-8")
        (examples / "sample-screenplay.fountain").write_text(
            "INT. WORKSHOP - NIGHT\\n\\nA mechanic enters.\\n", encoding="utf-8")
        result = load_sample_project(self.root)
        self.assertEqual(result["config"]["project_id"], "starter-film")
        self.assertIn("A mechanic enters", result["screenplay_text"])
        self.assertFalse((self.root / "studio-project.json").exists())

    def test_save_project_writes_screenplay_and_workflow(self):
        result = save_project(self.root, self.payload())
        self.assertEqual(result["project_id"], "ui-test-film")
        self.assertGreater(result["stage_count"], 0)
        self.assertTrue((self.root / "projects/ui-test-film/screenplay.fountain").is_file())
        self.assertTrue((self.root / "build/studio-workflow.json").is_file())
        self.assertEqual(project_status(self.root)["project"]["title"], "UI Test Film")

    def test_project_status_exposes_stage_execution_diagnostics(self):
        save_project(self.root, self.payload())
        workflow_path = self.root / "build/studio-workflow.json"
        workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
        stage_id = workflow["stages"][0]["id"]
        state = {"stages": {stage_id: {
            "status": "failed", "attempts": 2, "last_started_at": "2026-12-29T08:00:00+00:00",
            "last_finished_at": "2026-12-29T08:01:00+00:00", "exit_code": 1,
            "error": "test failure", "stdout": "diagnostic output"}}}
        (self.root / "build/studio-state.json").write_text(json.dumps(state), encoding="utf-8")
        result = project_status(self.root)
        stage = next(item for item in result["stages"] if item["id"] == stage_id)
        self.assertEqual(stage["attempts"], 2)
        self.assertEqual(stage["exit_code"], 1)
        self.assertEqual(stage["stdout"], "diagnostic output")
        self.assertEqual(stage["error"], "test failure")
        self.assertEqual(stage["last_finished_at"], "2026-12-29T08:01:00+00:00")

    def test_dashboard_surfaces_hunyuan_video15_readiness_from_existing_comfyui_inspection(self):
        html = (Path(__file__).resolve().parents[1] / "studio_ui/static/index.html").read_text(encoding="utf-8")
        self.assertIn("d.hunyuan_video15_i2v", html)
        self.assertIn("HunyuanVideo 1.5 I2V:", html)
        self.assertIn("missingNodes", html)
        self.assertIn("missingFiles", html)
        self.assertIn("Presence is not proof of generation.", html)

    def test_dashboard_exposes_workflow_progress_and_retry_diagnostics(self):
        html = (Path(__file__).resolve().parents[1] / "studio_ui/static/index.html").read_text(encoding="utf-8")
        self.assertIn('id="stageProgress"', html)
        self.assertIn('id="retryFailed"', html)
        self.assertIn('s.attempts', html)
        self.assertIn('s.stdout', html)
        self.assertIn('Last run output', html)
        self.assertIn('missing_dependencies', html)

    def test_custom_aspect_ratio_is_saved_and_validated(self):
        payload = self.payload()
        payload["config"].update({"aspect_ratio": "custom", "aspect_width": 1080, "aspect_height": 1920})
        save_project(self.root, payload)
        saved = json.loads((self.root / "studio-project.json").read_text())
        self.assertEqual(saved["aspect_ratio"], "custom")
        self.assertEqual(saved["aspect_width"], 1080)
        with self.assertRaisesRegex(ValueError, "custom aspect ratio"):
            bad = self.payload()
            bad["config"].update({"aspect_ratio": "custom", "aspect_width": 10, "aspect_height": 1920})
            save_project(self.root, bad)

    def test_missing_screenplay_is_rejected(self):
        payload = self.payload()
        payload.pop("screenplay_text")
        with self.assertRaisesRegex(ValueError, "screenplay file does not exist"):
            save_project(self.root, payload)

    def test_screenplay_path_traversal_is_rejected(self):
        payload = self.payload()
        payload["config"]["screenplay"] = "../outside.fountain"
        with self.assertRaisesRegex(ValueError, "escapes"):
            save_project(self.root, payload)

    def test_approval_is_written_only_for_configured_gate(self):
        save_project(self.root, self.payload())
        workflow = {"stages": [{"id": "creative_approval", "name": "Creative approval",
            "inputs": [], "outputs": [], "depends_on": [], "command": None,
            "approval_file": "approvals/ui-test-creative.json"}]}
        (self.root / "build/studio-workflow.json").write_text(
            json.dumps(workflow), encoding="utf-8")
        result = approve_stage(self.root, "creative_approval", "Reviewer", "Reviewed the story bible.")
        record = json.loads((self.root / result["approval_file"]).read_text(encoding="utf-8"))
        self.assertTrue(record["approved"])
        self.assertEqual(record["reviewer"], "Reviewer")
        self.assertEqual(record["notes"], "Reviewed the story bible.")

    def test_fingerprinted_stage_approval_is_bound_to_reviewed_files(self):
        save_project(self.root, self.payload())
        build = self.root / "build"
        build.mkdir(exist_ok=True)
        (build / "resource-plan.json").write_text("plan-v1")
        workflow = {"stages": [{"id": "video_generation_approval", "name": "Approve generation",
            "inputs": ["build/resource-plan.json"], "outputs": [], "depends_on": [], "command": None,
            "approval_file": "approvals/video-generation.json",
            "approval_fingerprint_inputs": ["build/resource-plan.json"]}]}
        (build / "studio-workflow.json").write_text(json.dumps(workflow), encoding="utf-8")
        result = approve_stage(self.root, "video_generation_approval", "Director", "Reviewed plan.")
        record = json.loads((self.root / result["approval_file"]).read_text(encoding="utf-8"))
        self.assertIn("build/resource-plan.json", record["input_fingerprints"])
        self.assertEqual(project_status(self.root)["stages"][0]["status"], "completed")
        (build / "resource-plan.json").write_text("plan-v2")
        self.assertEqual(project_status(self.root)["stages"][0]["status"], "awaiting_approval")

    def test_build_shot_corrections_uses_available_reports_and_writes_plan(self):
        build = self.root / "build"
        build.mkdir()
        review = {"project_id": "p", "regeneration_queue": [{
            "asset_id": "asset-1", "status": "queued_for_human_approval",
            "reason_codes": [], "regeneration_request": {
                "asset_id": "asset-1", "shot_id": "shot-1", "prompt": "original",
                "negative_prompt": "blur", "width": 1024, "height": 576}}]}
        (build / "visual_review_package.json").write_text(json.dumps(review))
        temporal = {"results": [{"asset_id": "asset-1", "status": "review",
            "issues": [{"code": "abrupt_visual_change_suspected", "timestamp_seconds": 1.5}]}]}
        (build / "temporal_consistency_report.json").write_text(json.dumps(temporal))
        result = build_shot_corrections(self.root)
        self.assertEqual(result["summary"]["correction_count"], 1)
        plan = json.loads((build / "shot_correction_plan.json").read_text())
        self.assertEqual(plan["corrections"][0]["diagnostic_evidence_count"], 1)
        self.assertIn("abrupt_visual_change_suspected",
            [x["issue"] for x in plan["corrections"][0]["corrections"]])

    def test_build_shot_corrections_requires_visual_review_package(self):
        with self.assertRaisesRegex(ValueError, "Run visual review first"):
            build_shot_corrections(self.root)

    def test_media_correction_approval_requires_reviewer_and_safe_paths(self):
        from studio_ui.server import create_media_correction_approval
        payload = {"action": "audio_correction", "reviewer": "Editor", "approval_id": "mix-fix-1",
            "timeline_file": "build/audio_timeline.json",
            "corrected_timeline_file": "build/audio_timeline_corrected.json",
            "output_file": "build/audio_corrected.wav",
            "operations": [{"event_id": "line-1", "operation": "set_gain", "gain_multiplier": 0.8}]}
        result = create_media_correction_approval(self.root, payload)
        record = json.loads((self.root / result["approval_file"]).read_text())
        self.assertTrue(record["approved"])
        self.assertEqual(record["execution_status"], "approved_not_executed")
        with self.assertRaisesRegex(ValueError, "already exists"):
            create_media_correction_approval(self.root, payload)
        unsafe = dict(payload, approval_id="unsafe", output_file="../outside.wav")
        with self.assertRaisesRegex(ValueError, "escapes"):
            create_media_correction_approval(self.root, unsafe)

    def test_media_correction_approval_rejects_unknown_action(self):
        from studio_ui.server import create_media_correction_approval
        with self.assertRaisesRegex(ValueError, "action must be"):
            create_media_correction_approval(self.root, {"action": "regenerate_video"})

    def test_unknown_stage_cannot_be_approved(self):
        save_project(self.root, self.payload())
        with self.assertRaisesRegex(ValueError, "not an approval gate"):
            approve_stage(self.root, "unknown-stage", "Reviewer", "")


    def test_routed_audio_media_approval_requires_matching_lane_and_explicit_operations(self):
        from studio_ui.server import prepare_routed_media_correction_approval
        (self.root / "build").mkdir()
        (self.root / "build/shot_correction_plan.json").write_text(json.dumps({
            "automatic_generation_performed": False, "corrections": [{
                "asset_id": "audio-asset", "corrections": [{"issue": "audio_clipping"}],
                "correction_route": {"action": "audio_correction"}}]}))
        payload = {"action": "audio_correction", "reviewer": "Director",
            "approval_id": "audio-route-1", "timeline_file": "build/audio.json",
            "corrected_timeline_file": "build/audio-fixed.json", "output_file": "build/mix.wav",
            "operations": [{"event_id": "dialogue-1", "operation": "set_gain", "gain_multiplier": 0.7}]}
        with self.assertRaisesRegex(ValueError, "does not match"):
            prepare_routed_media_correction_approval(self.root, "audio-asset",
                dict(approval=payload, action="editing_timeline_correction"))
        result = prepare_routed_media_correction_approval(self.root, "audio-asset", payload)
        record = json.loads((self.root / result["approval_file"]).read_text())
        self.assertEqual(record["asset_id"], "audio-asset")
        self.assertEqual(record["correction_route"], "audio_correction")
        self.assertEqual(record["execution_status"], "approved_not_executed")
        self.assertEqual(record["operations"][0]["gain_multiplier"], 0.7)

    def test_routed_media_approval_rejects_missing_asset_or_automatic_plan(self):
        from studio_ui.server import prepare_routed_media_correction_approval
        (self.root / "build").mkdir()
        (self.root / "build/shot_correction_plan.json").write_text(json.dumps({
            "automatic_generation_performed": True, "corrections": []}))
        with self.assertRaisesRegex(ValueError, "no-automatic-generation"):
            prepare_routed_media_correction_approval(self.root, "missing", {})

    def test_routed_image_correction_prepares_retry_only_after_human_approval(self):
        from studio_ui.server import prepare_image_correction_approval
        (self.root / "build").mkdir()
        original = {"job_id": "image-1", "project_id": "film", "asset_id": "asset-img",
            "subject_type": "shot", "subject_id": "shot-1", "prompt": "original frame",
            "negative_prompt": "blur", "width": 1024, "height": 576, "seed": 19}
        (self.root / "build/visual_review_package.json").write_text(json.dumps({
            "automatic_regeneration_performed": False,
            "regeneration_queue": [{"asset_id": "asset-img", "status": "queued_for_human_approval",
                "attempts_remaining": 2, "attempts_used": 0, "regeneration_request": original}]}))
        (self.root / "build/shot_correction_plan.json").write_text(json.dumps({
            "automatic_generation_performed": False, "automatic_prompt_rewrite_performed": False,
            "corrections": [{"asset_id": "asset-img", "original_prompt": "original frame",
                "corrections": [{"issue": "expected_entity_not_detected"}],
                "correction_route": {"action": "image_keyframe_regeneration_candidate"}}]}))
        with self.assertRaisesRegex(ValueError, "approve the revised shot prompt"):
            prepare_image_correction_approval(self.root, "asset-img", "Director")
        (self.root / "build/approved_shot_corrections.json").write_text(json.dumps({
            "automatic_generation_performed": False,
            "approved_corrections": [{"approval": {"asset_id": "asset-img", "approved": False,
                "reviewer": "Director"}, "execution_status": "approved_not_executed",
                "original_request": original, "revised_prompt": "unapproved"}]}))
        with self.assertRaisesRegex(ValueError, "explicit approval"):
            prepare_image_correction_approval(self.root, "asset-img", "Director")
        (self.root / "build/approved_shot_corrections.json").write_text(json.dumps({
            "automatic_generation_performed": False,
            "approved_corrections": [{"approval": {"asset_id": "asset-img", "approved": True,
                "reviewer": "Director"}, "execution_status": "approved_not_executed",
                "original_request": original, "revised_prompt": "approved corrected frame"}]}))
        result = prepare_image_correction_approval(self.root, "asset-img", "Director")
        self.assertEqual(result["route"], "image_keyframe_regeneration_candidate")
        self.assertEqual(result["output_path"], "build/approved_regeneration_requests.json")
        approval = json.loads((self.root / result["output_path"]).read_text())
        item = approval["approved_requests"][0]
        self.assertEqual(item["execution_status"], "approved_not_executed")
        self.assertEqual(item["original_request"]["seed"], 19)
        self.assertFalse(approval["automatic_generation_performed"])

    def test_routed_image_correction_rejects_wrong_route(self):
        from studio_ui.server import prepare_image_correction_approval
        (self.root / "build").mkdir()
        (self.root / "build/visual_review_package.json").write_text(json.dumps({}))
        (self.root / "build/shot_correction_plan.json").write_text(json.dumps({
            "automatic_generation_performed": False, "automatic_prompt_rewrite_performed": False,
            "corrections": [{"asset_id": "asset-img",
                "correction_route": {"action": "audio_correction"}}]}))
        with self.assertRaisesRegex(ValueError, "not routed to image"):
            prepare_image_correction_approval(self.root, "asset-img", "Director")

    def test_video_regeneration_approval_locks_keyframe_and_validates_inputs(self):
        from studio_ui.server import create_video_regeneration_approval
        (self.root / "build").mkdir()
        (self.root / "build/keyframe.png").write_bytes(b"approved frame")
        (self.root / "build/video-workflow.json").write_text(json.dumps({
            "workflow": {"1": {"inputs": {"text": "placeholder"}}},
            "bindings": {"prompt": "1.inputs.text"}}))
        payload = {"reviewer": "Director", "approval_id": "clip-retry-1",
            "original_request": {"job_id": "video-1", "project_id": "film",
                "scene_id": "scene-1", "shot_id": "shot-1", "prompt": "walk forward",
                "duration_seconds": 4, "width": 832, "height": 480, "fps": 24,
                "seed": 42, "reference_image_filename": "hero.png",
                "approved_keyframe_file": "build/keyframe.png",
                "workflow_template_file": "build/video-workflow.json"}}
        result = create_video_regeneration_approval(self.root, payload)
        record = json.loads((self.root / result["approval_file"]).read_text())
        self.assertTrue(record["approved"])
        self.assertEqual(record["execution_status"], "approved_not_executed")
        self.assertEqual(len(record["original_request"]["approved_keyframe_sha256"]), 64)
        with self.assertRaisesRegex(ValueError, "already exists"):
            create_video_regeneration_approval(self.root, payload)

    def test_video_regeneration_approval_rejects_path_escape(self):
        from studio_ui.server import create_video_regeneration_approval
        payload = {"reviewer": "Director", "approval_id": "clip-retry-unsafe",
            "original_request": {"job_id": "video-1", "project_id": "film",
                "scene_id": "scene-1", "shot_id": "shot-1", "prompt": "walk",
                "duration_seconds": 4, "width": 832, "height": 480, "fps": 24,
                "reference_image_filename": "hero.png",
                "approved_keyframe_file": "../outside.png",
                "workflow_template_file": "workflow.json"}}
        with self.assertRaisesRegex(ValueError, "escapes"):
            create_video_regeneration_approval(self.root, payload)


    def test_routed_video_correction_prepares_locked_one_use_approval(self):
        from studio_ui.server import prepare_video_correction_approval
        (self.root / "build").mkdir()
        (self.root / "refs").mkdir()
        (self.root / "refs/approved.png").write_bytes(b"approved keyframe")
        (self.root / "workflows").mkdir()
        (self.root / "workflows/video.json").write_text(json.dumps({
            "workflow": {"1": {"inputs": {"text": "placeholder"}}},
            "bindings": {"prompt": "1.inputs.text"}}))
        original = {"job_id": "job-1", "project_id": "film", "scene_id": "scene-1",
            "shot_id": "shot-1", "prompt": "original motion", "negative_prompt": "flicker",
            "duration_seconds": 4, "width": 832, "height": 480, "fps": 24, "seed": 77,
            "reference_asset_ids": ["hero"], "reference_strength": 0.8}
        (self.root / "build/visual_review_package.json").write_text(json.dumps({
            "regeneration_queue": [{"asset_id": "asset-1", "regeneration_request": original}]}))
        (self.root / "build/shot_correction_plan.json").write_text(json.dumps({
            "automatic_generation_performed": False, "corrections": [{
                "asset_id": "asset-1", "original_prompt": "original motion",
                "correction_route": {"action": "video_regeneration_candidate"}}]}))
        (self.root / "build/approved_shot_corrections.json").write_text(json.dumps({
            "approved_corrections": [{"approval": {"asset_id": "asset-1", "approved": True,
                "reviewer": "Director", "notes": "reviewed"},
                "revised_prompt": "approved motion edit"}]}))
        result = prepare_video_correction_approval(self.root, "asset-1", "Director",
            "video-retry-1", "refs/approved.png", "workflows/video.json", "hero-shot.png")
        record = json.loads((self.root / result["approval_file"]).read_text())
        self.assertEqual(result["route"], "video_regeneration_candidate")
        self.assertEqual(record["execution_status"], "approved_not_executed")
        self.assertEqual(record["original_request"]["seed"], 77)
        self.assertEqual(record["original_request"]["negative_prompt"], "flicker")
        self.assertEqual(record["revised_prompt"], "approved motion edit")

    def test_routed_video_correction_rejects_unapproved_or_wrong_lane(self):
        from studio_ui.server import prepare_video_correction_approval
        (self.root / "build").mkdir()
        (self.root / "build/visual_review_package.json").write_text(json.dumps({
            "regeneration_queue": [{"asset_id": "asset-1", "regeneration_request": {"prompt": "p"}}]}))
        (self.root / "build/shot_correction_plan.json").write_text(json.dumps({
            "automatic_generation_performed": False, "corrections": [{
                "asset_id": "asset-1", "original_prompt": "p",
                "correction_route": {"action": "editing_timeline_correction"},
                "human_edit": {"approved": False}}]}))
        with self.assertRaisesRegex(ValueError, "not routed to video"):
            prepare_video_correction_approval(self.root, "asset-1", "Director",
                "retry-2", "key.png", "workflow.json", "hero.png")



    def test_release_qc_dashboard_reports_manifest_not_yet_inspected(self):
        build = self.root / "build"
        build.mkdir()
        (build / "delivery_manifest.json").write_text(json.dumps({"assets": []}), encoding="utf-8")
        result = release_qc_snapshot(self.root)
        self.assertEqual(result["status"], "not_run")
        self.assertIsNone(result["report"])

    def test_release_qc_dashboard_runs_and_persists_report(self):
        from unittest.mock import patch
        build = self.root / "build"
        build.mkdir()
        (build / "master.mp4").write_bytes(b"video")
        (build / "delivery_manifest.json").write_text(json.dumps({
            "project": {"project_id": "dashboard-test"},
            "assets": [{"asset_id": "master", "role": "film_master", "path": "build/master.mp4"}]
        }), encoding="utf-8")
        with patch("quality.release_qc.inspect_video", return_value={
            "status": "inspected", "duration_seconds": 10.0, "width": 1920,
            "height": 1080, "frame_rate": "24/1", "issues": []}):
            result = release_qc_snapshot(self.root, run=True)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["report"]["release_qc_status"], "passed")
        self.assertTrue((build / "qc_report.json").is_file())
        latest = release_qc_snapshot(self.root)
        self.assertEqual(latest["status"], "available")
        self.assertEqual(latest["report"]["summary"]["inspected_count"], 1)
    def test_delivery_configuration_loads_defaults_and_saves_validated_settings(self):
        from studio_ui.server import load_delivery_config, save_delivery_config
        loaded = load_delivery_config(self.root)
        self.assertFalse(loaded["saved"])
        config = loaded["config"]
        config["project"].update({"project_id": "delivery-test", "title": "Delivery Test",
                                  "required_roles": ["film_master", "provenance_record", "qc_report"]})
        config["exports"]["profiles"] = ["landscape_1080p", "vertical_1080p"]
        config["audio"]["timeline_file"] = "build/audio_timeline.json"
        result = save_delivery_config(self.root, {"config": config})
        self.assertTrue(result["saved"])
        self.assertTrue((self.root / "build/delivery-controller.json").is_file())
        reloaded = load_delivery_config(self.root)
        self.assertTrue(reloaded["saved"])
        self.assertEqual(reloaded["config"]["project"]["project_id"], "delivery-test")
        self.assertEqual(reloaded["config"]["exports"]["profiles"],
                         ["landscape_1080p", "vertical_1080p"])
        config["project"]["assembly_revision_id"] = "revision-001"
        config["master_file"] = "build/scene-to-shot/delivery-test/assembly-revisions/revision-001/final_film.mp4"
        config["path_overrides"] = {"film_master": config["master_file"]}
        revised = save_delivery_config(self.root, {"config": config})
        self.assertEqual(revised["config"]["project"]["assembly_revision_id"], "revision-001")
        self.assertEqual(revised["config"]["path_overrides"]["film_master"], config["master_file"])
        self.assertEqual(load_delivery_config(self.root)["config"]["project"]["assembly_revision_id"], "revision-001")


    def test_delivery_configuration_rejects_unsafe_revision_id(self):
        from studio_ui.server import load_delivery_config, save_delivery_config
        config = load_delivery_config(self.root)["config"]
        config["project"].update({"project_id":"safe-revision","title":"Safe Revision",
                                  "required_roles":["film_master"],"assembly_revision_id":"../outside"})
        with self.assertRaisesRegex(ValueError,"assembly_revision_id"):
            save_delivery_config(self.root,{"config":config})

    def test_delivery_configuration_rejects_unsafe_paths_and_unknown_profiles(self):
        from studio_ui.server import load_delivery_config, save_delivery_config
        config = load_delivery_config(self.root)["config"]
        config["project"].update({"project_id": "safe", "title": "Safe",
                                  "required_roles": ["film_master"]})
        config["master_file"] = "../outside.mp4"
        with self.assertRaisesRegex(ValueError, "escapes"):
            save_delivery_config(self.root, {"config": config})
        config["master_file"] = "build/final_film.mp4"
        config["exports"]["profiles"] = ["unlisted_profile"]
        with self.assertRaisesRegex(ValueError, "supported landscape"):
            save_delivery_config(self.root, {"config": config})

    def test_delivery_configuration_rejects_empty_required_roles_and_bad_metadata(self):
        from studio_ui.server import load_delivery_config, save_delivery_config
        config = load_delivery_config(self.root)["config"]
        config["project"].update({"project_id": "safe", "title": "Safe", "required_roles": []})
        with self.assertRaisesRegex(ValueError, "required_roles"):
            save_delivery_config(self.root, {"config": config})
        config["project"]["required_roles"] = ["film_master"]
        config["asset_metadata"] = {"film_master": {"license": 123}}
        with self.assertRaisesRegex(ValueError, "must be text"):
            save_delivery_config(self.root, {"config": config})


    def test_browser_project_form_exposes_visual_style_and_aspect_ratio_choices(self):
        html = (Path(__file__).resolve().parents[1] / "studio_ui/static/index.html").read_text(encoding="utf-8")
        self.assertIn('id="aspectRatio"', html)
        self.assertIn('value="16:9"', html)
        self.assertIn('value="9:16"', html)
        self.assertIn('value="1:1"', html)
        self.assertIn('value="4:5"', html)
        self.assertIn('value="custom"', html)
        self.assertIn('id="style"', html)
        self.assertIn('value="balanced_hybrid"', html)
        self.assertIn('value="cinematic_photoreal"', html)
        self.assertIn('value="stylized_3d"', html)
        self.assertIn('visual_style:el("style").value', html)
        self.assertIn('aspect_ratio:el("aspectRatio").value', html)


    def test_browser_exposes_free_procedural_sound_effect_and_music_engines(self):
        html = (Path(__file__).resolve().parents[1] / "studio_ui/static/index.html").read_text(encoding="utf-8")
        audio_package = (Path(__file__).resolve().parents[1] / "production/audio_package.py").read_text(encoding="utf-8")
        self.assertIn('<option value="procedural">Procedural — free local generated effects / ambience</option>', html)
        self.assertIn('<option value="procedural">Procedural — free local generated music</option>', html)
        self.assertIn('backend_name not in {"mock", "procedural", "moss"}', audio_package)
        self.assertIn('music_backend_name not in {"none", "mock", "procedural", "acestep"}', audio_package)

    def test_browser_exposes_voice_continuity_and_final_editing_controls(self):
        html = (Path(__file__).resolve().parents[1] / "studio_ui/static/index.html").read_text(encoding="utf-8")
        self.assertIn('id="synthesizeDialogue"', html)
        self.assertIn('id="dialogueVoiceCastFile"', html)
        self.assertIn('id="consistencyGallery"', html)
        self.assertIn('id="characterReviewGallery"', html)
        self.assertIn('id="assemblyPlan"', html)
        self.assertIn('id="assemblyRender"', html)
        self.assertIn('id="finalFilmReviewSummary"', html)


if __name__ == "__main__":
    unittest.main()


class StudioUiHttpSecurityTests(unittest.TestCase):
    def test_remote_api_requires_bearer_token_but_serves_login_page(self):
        import threading
        import urllib.error
        import urllib.request
        from http.server import ThreadingHTTPServer
        from studio_ui.server import make_handler

        token = "test-token-that-must-not-appear-in-url"
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(Path.cwd(), token))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urllib.request.urlopen(base + "/", timeout=3) as response:
                self.assertEqual(response.status, 200)
                self.assertIn("Studio access token", response.read().decode("utf-8"))

            with self.assertRaises(urllib.error.HTTPError) as denied:
                urllib.request.urlopen(base + "/api/health", timeout=3)
            self.assertEqual(denied.exception.code, 401)

            request = urllib.request.Request(base + "/api/health",
                headers={"Authorization": "Bearer " + token})
            with urllib.request.urlopen(request, timeout=3) as response:
                self.assertEqual(response.status, 200)
                self.assertTrue(json.loads(response.read())["ok"])

            request = urllib.request.Request(base + "/api/health?token=" + token)
            with self.assertRaises(urllib.error.HTTPError) as query_denied:
                urllib.request.urlopen(request, timeout=3)
            self.assertEqual(query_denied.exception.code, 401)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

