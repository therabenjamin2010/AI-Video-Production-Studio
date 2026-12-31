"""Build an integrated, dependency-aware production workflow from a project configuration."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
from typing import Any

from production.aspect_ratio import resolve_aspect_ratio


def build_workflow(project: dict[str, Any], python: str = sys.executable) -> dict[str, Any]:
    required = ("project_id", "screenplay")
    for key in required:
        if not isinstance(project.get(key), str) or not project[key].strip():
            raise ValueError(f"project config requires non-empty {key}")
    root = Path(project.get("output_dir", "build"))
    p = lambda name: str(root / name)
    backends = project.get("backends", {})
    image_backend = backends.get("image", "mock")
    video_backend = backends.get("video", "mock")
    tts_backend = backends.get("tts", "mock")
    if image_backend not in {"mock", "comfyui"}:
        raise ValueError("backends.image must be mock or comfyui")
    if video_backend not in {"mock", "comfyui-workflow"}:
        raise ValueError("backends.video must be mock or comfyui-workflow")
    if tts_backend not in {"mock", "piper"}:
        raise ValueError("backends.tts must be mock or piper")
    if video_backend == "comfyui-workflow" and image_backend != "comfyui":
        raise ValueError("real video generation requires ComfyUI image references; set backends.image to comfyui")
    server = str(project.get("comfyui_server", "http://127.0.0.1:8188"))
    video_quality_mode = project.get("video_quality_mode", "balanced")
    if video_quality_mode not in {"balanced", "maximum"}:
        raise ValueError("video_quality_mode must be balanced or maximum")
    aspect = resolve_aspect_ratio(project)
    timeout_seconds = project.get("stage_timeout_seconds", 1800)
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int) or not 1 <= timeout_seconds <= 86400:
        raise ValueError("stage_timeout_seconds must be an integer from 1 to 86400")
    stages: list[dict[str, Any]] = []

    def add(stage_id: str, name: str, command: list[str] | None,
            inputs: list[str] | None = None, outputs: list[str] | None = None,
            depends: list[str] | None = None, approval_file: str | None = None,
            approval_fingerprint_inputs: list[str] | None = None) -> None:
        row: dict[str, Any] = {"id": stage_id, "name": name,
            "inputs": inputs or [], "outputs": outputs or [],
            "depends_on": depends or [], "command": command,
            "timeout_seconds": timeout_seconds}
        if approval_file:
            row["approval_file"] = approval_file
        if approval_fingerprint_inputs:
            row["approval_fingerprint_inputs"] = approval_fingerprint_inputs
        stages.append(row)

    storyboard_dir = p("storyboard")
    storyboard_cmd = [python, "-m", "storyboard.pipeline", project["screenplay"],
         "--project-id", project["project_id"], "--script-id", project.get("script_id", "screenplay-v1"),
         "--title", project.get("title", project["project_id"]),
         "--output-dir", storyboard_dir, "--visual-style", project.get("visual_style", "balanced_hybrid"),
         "--style-strength", str(project.get("style_strength", 1.0))]
    if project.get("shots_per_scene") is not None:
        storyboard_cmd += ["--shots-per-scene", str(project["shots_per_scene"])]
    if project.get("default_scene_seconds") is not None:
        storyboard_cmd += ["--default-scene-seconds", str(project["default_scene_seconds"])]
    routing_overrides_file = project.get("production_routing_overrides")
    storyboard_inputs = [project["screenplay"]]
    if routing_overrides_file is not None:
        if not isinstance(routing_overrides_file, str) or not routing_overrides_file.strip():
            raise ValueError("production_routing_overrides must be a non-empty project-relative path")
        routing_path = Path(routing_overrides_file)
        if routing_path.is_absolute() or ".." in routing_path.parts:
            raise ValueError("production_routing_overrides must stay inside the project directory")
        storyboard_cmd += ["--routing-overrides", routing_overrides_file]
        storyboard_inputs.append(routing_overrides_file)
    if project.get("visual_style") == "custom":
        custom_style = project.get("custom_style_description")
        if not isinstance(custom_style, str) or not custom_style.strip():
            raise ValueError("custom visual_style requires custom_style_description")
        storyboard_cmd += ["--custom-style-description", custom_style]
    storyboard_cmd += ["--aspect-ratio", aspect["label"]]
    add("storyboard", "Parse screenplay, plan shots, bibles, style and continuity",
        storyboard_cmd,
        storyboard_inputs, [p("storyboard/shots.json"), p("storyboard/visual_references.json"),
        p("storyboard/characters.json"), p("storyboard/environments.json"),
        p("storyboard/voice_briefs.json"), p("storyboard/continuity_report.json")])
    blender_manifest = project.get("blender_preview_manifest")
    blender_preview_kind = project.get("blender_preview_kind", "camera")
    control_video_mode = project.get("control_video_mode", "depth")
    blender_handoff_enabled = blender_manifest is not None
    blender_scene_manifest = project.get(
        "three_d_scene_manifest",
        p("three-d/" + project["project_id"] + "/scene_manifest.json"),
    )
    if blender_handoff_enabled:
        if not isinstance(blender_manifest, str) or not blender_manifest.strip():
            raise ValueError("blender_preview_manifest must be a non-empty project-relative path")
        manifest_path = Path(blender_manifest)
        if manifest_path.is_absolute() or ".." in manifest_path.parts:
            raise ValueError("blender_preview_manifest must stay inside the project directory")
        if video_backend != "comfyui-workflow":
            raise ValueError("Blender MP4 control handoff requires backends.video=comfyui-workflow")
        if blender_preview_kind not in {"camera", "character"}:
            raise ValueError("blender_preview_kind must be camera or character")
        if control_video_mode not in {"rgb", "depth", "pose", "edge"}:
            raise ValueError("control_video_mode must be rgb, depth, pose or edge")
        template_path = project.get("video_workflow_template")
        if not isinstance(template_path, str) or not template_path.strip():
            raise ValueError("Blender MP4 handoff requires video_workflow_template")
        try:
            template_document = json.loads(Path(template_path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("Blender MP4 handoff requires a readable VACE workflow template") from exc
        if not isinstance(template_document, dict) or template_document.get("task") != "vace-video-control":
            raise ValueError("Blender MP4 handoff requires a task='vace-video-control' workflow template")

    resource_plan_cmd = [python, "-m", "production.resource_planner", p("storyboard/shots.json"),
        "--backend", video_backend, "--width", str(aspect["video"]["width"]),
        "--height", str(aspect["video"]["height"]), "--fps", str(aspect["fps"]),
        "--output", p("resource_plan.json"),
        "--asset-registry", p("three-d/" + project["project_id"] + "/assets.json"),
        "--project-root", ".", "--project-id", project["project_id"]]
    if blender_handoff_enabled:
        resource_plan_cmd += ["--blender-preview-kind", blender_preview_kind,
                              "--control-video-mode", control_video_mode]
    parallel_device_isolation = project.get("parallel_device_isolation", False)
    if not isinstance(parallel_device_isolation, bool):
        raise ValueError("parallel_device_isolation must be boolean and may be enabled only after separate render/inference devices are measured")
    if parallel_device_isolation:
        resource_plan_cmd.append("--parallel-device-isolation")
    add("resource_plan", "Estimate stage dependencies and conservative resource lanes without executing jobs",
        resource_plan_cmd, [p("storyboard/shots.json")], [p("resource_plan.json")], ["storyboard"])
    add("scene_continuity", "Build shared scene identity, environment, lighting, style and shot-boundary locks",
        [python, "-m", "production.scene_continuity", p("storyboard/shots.json"),
         "--width", str(aspect["video"]["width"]), "--height", str(aspect["video"]["height"]),
         "--fps", str(aspect["fps"]), "--output", p("scene_continuity_manifest.json")],
        [p("storyboard/shots.json")], [p("scene_continuity_manifest.json")], ["storyboard"])
    add("threejs_runtime_preflight", "Check Playwright, Chromium and ffmpeg only when a shot is routed to Three.js",
        [python, "-m", "production.threejs_preflight", p("resource_plan.json"),
         "--output", p("threejs_runtime_preflight.json")],
        [p("resource_plan.json")], [p("threejs_runtime_preflight.json")], ["resource_plan"])
    add("shot_prompt_manifest", "Export reviewable image prompts, camera and continuity metadata for every shot",
        [python, "-m", "generation.shot_prompt_manifest", p("storyboard/shots.json"),
         "--width", str(aspect["image"]["width"]), "--height", str(aspect["image"]["height"]),
         "--output", p("shot_prompt_manifest.json")],
        [p("storyboard/shots.json")], [p("shot_prompt_manifest.json")], ["storyboard"])
    add("creative_approval", "Human approval of character, environment and creative baselines",
        None, [p("storyboard/continuity_report.json"), p("shot_prompt_manifest.json")], [],
        ["storyboard", "shot_prompt_manifest", "scene_continuity"], project.get("creative_approval_file", "approvals/creative-baselines.json"))

    image_cmd = [python, "-m", "generation.runner", p("storyboard/visual_references.json"),
                 "--backend", image_backend, "--output", p("reference_image_manifest.json")]
    if image_backend == "comfyui":
        checkpoint = project.get("image_checkpoint")
        if checkpoint:
            image_cmd += ["--checkpoint", checkpoint, "--server", server]
        else:
            image_cmd = None
    add("reference_images", "Generate character, environment and prop reference images",
        image_cmd, [p("storyboard/visual_references.json")],
        [p("reference_image_manifest.json")] if image_cmd else [],
        ["creative_approval"])
    bridge_cmd = [python, "-m", "generation.asset_bridge", p("reference_image_manifest.json"),
                  "--server", server, "--output-dir", p("reference_images"),
                  "--output-map", p("character_reference_map.json")]
    add("reference_bridge", "Transfer generated reference candidates into ComfyUI input",
        bridge_cmd, [p("reference_image_manifest.json")],
        [p("character_reference_map.json")], ["reference_images"])
    add("reference_visual_qc", "Inspect local character, environment and prop reference images",
        [python, "-m", "quality.visual_qc", p("character_reference_map.json"),
         "--base-dir", ".", "--output", p("reference_visual_qc_report.json")],
        [p("character_reference_map.json")], [p("reference_visual_qc_report.json")], ["reference_bridge"])
    reference_dependency = "reference_bridge"
    if image_backend == "comfyui":
        add("reference_approval", "Human approval of generated character and environment reference images",
            None, [p("reference_image_manifest.json"), p("character_reference_map.json"),
                   p("reference_visual_qc_report.json")], [],
            ["reference_visual_qc"], project.get("visual_reference_approval_file", "approvals/visual-references.json"))
        reference_dependency = "reference_approval"

    keyframe_cmd = [python, "-m", "generation.shot_image_runner", p("storyboard/shots.json"),
                    "--backend", image_backend, "--output", p("keyframe_manifest.json"),
                    "--width", str(aspect["image"]["width"]), "--height", str(aspect["image"]["height"]),
                    "--character-bibles", p("storyboard/characters.json"),
                    "--environment-bibles", p("storyboard/environments.json")]
    if image_backend == "comfyui":
        keyframe_cmd += ["--server", server, "--checkpoint", project.get("image_checkpoint", "")]
        keyframe_cmd += ["--reference-map", p("character_reference_map.json")]
        if not project.get("image_checkpoint"):
            keyframe_cmd = None
    add("shot_keyframes", "Generate storyboard shot keyframes with character references",
        keyframe_cmd, [p("storyboard/shots.json"), p("storyboard/characters.json"),
                       p("storyboard/environments.json")] +
        ([p("character_reference_map.json")] if image_backend == "comfyui" else []),
        [p("keyframe_manifest.json")] if keyframe_cmd else [],
        [reference_dependency])
    shot_bridge_cmd = [python, "-m", "generation.asset_bridge", p("keyframe_manifest.json"),
                       "--server", server, "--output-dir", p("shot_keyframes"),
                       "--output-map", p("shot_reference_map.json")]
    add("shot_reference_bridge", "Transfer shot keyframes for video conditioning",
        shot_bridge_cmd, [p("keyframe_manifest.json")],
        [p("shot_reference_map.json")], ["shot_keyframes"])
    add("shot_visual_qc", "Inspect local shot keyframe images before video generation",
        [python, "-m", "quality.visual_qc", p("shot_reference_map.json"),
         "--base-dir", ".", "--output", p("shot_visual_qc_report.json")],
        [p("shot_reference_map.json")], [p("shot_visual_qc_report.json")], ["shot_reference_bridge"])

    video_generation_dependencies = ["shot_visual_qc", "resource_plan", "threejs_runtime_preflight", "scene_continuity"]
    generation_approval_inputs = [p("resource_plan.json"), p("shot_visual_qc_report.json"),
                                  p("threejs_runtime_preflight.json"), p("scene_continuity_manifest.json")]
    if Path(blender_scene_manifest).is_file():
        generation_approval_inputs.append(blender_scene_manifest)
    if blender_handoff_enabled:
        add("blender_preview_approval",
            "Human approval of the exact Blender MP4 preview manifest selected for VACE control",
            None, [blender_manifest, p("storyboard/shots.json"), p("resource_plan.json")], [],
            ["storyboard", "resource_plan"],
            project.get("blender_preview_approval_file", "approvals/blender-previews.json"),
            approval_fingerprint_inputs=[blender_manifest, p("storyboard/shots.json"), p("resource_plan.json")])
        video_generation_dependencies.append("blender_preview_approval")
        generation_approval_inputs.append(blender_manifest)
    if video_backend in {"comfyui-workflow", "svd-xt-diffusers"}:
        add("video_generation_approval", "Human approval of the resource plan, QC and real video-generation launch",
            None, generation_approval_inputs, [],
            ["resource_plan", "shot_visual_qc", "threejs_runtime_preflight"] +
            (["blender_preview_approval"] if blender_handoff_enabled else []),
            project.get("video_generation_approval_file", "approvals/video-generation.json"),
            approval_fingerprint_inputs=generation_approval_inputs)
        video_generation_dependencies.append("video_generation_approval")

    video_cmd = [python, "-m", "production.hybrid_executor", p("storyboard/shots.json"),
                 "--resource-plan", p("resource_plan.json"),
                 "--project-id", project["project_id"],
                 "--blender-manifest", blender_scene_manifest,
                 "--output-dir", p("hybrid"),
                 "--output", p("video_manifest.json"),
                 "--backend", video_backend,
                 "--width", str(aspect["video"]["width"]),
                 "--height", str(aspect["video"]["height"]),
                 "--fps", str(aspect["fps"]),
                 "--quality-mode", video_quality_mode,
                 "--server", server,
                 "--continuity-manifest", p("scene_continuity_manifest.json")]
    if video_backend == "comfyui-workflow":
        template = project.get("video_workflow_template")
        if template:
            video_cmd += ["--workflow-template", template,
                          "--shot-reference-map", p("shot_reference_map.json"),
                          "--reference-map", p("character_reference_map.json"),
                          "--character-bibles", p("storyboard/characters.json"),
                          "--environment-bibles", p("storyboard/environments.json"),
                          "--approve", "--execute"]
        else:
            video_cmd = None
        if video_cmd is not None and blender_handoff_enabled:
            video_cmd += ["--blender-preview-manifest", blender_manifest,
                          "--blender-preview-kind", blender_preview_kind,
                          "--control-video-mode", control_video_mode]
    elif video_backend == "svd-xt-diffusers":
        video_cmd += ["--approve", "--execute"]
    else:
        # Mock mode remains a non-rendering validation path and does not launch Blender.
        video_cmd = [python, "-m", "generation.video_runner", p("storyboard/shots.json"),
                     "--backend", "mock", "--output", p("video_manifest.json")]

    hybrid_inputs = [p("storyboard/shots.json"), p("resource_plan.json"), p("scene_continuity_manifest.json")]
    if video_backend == "comfyui-workflow":
        hybrid_inputs += [p("shot_reference_map.json"), p("character_reference_map.json"),
                          p("storyboard/characters.json"), p("storyboard/environments.json")]
    if blender_handoff_enabled:
        hybrid_inputs.append(blender_manifest)
    if video_backend != "mock" and Path(blender_scene_manifest).is_file():
        hybrid_inputs.append(blender_scene_manifest)
    add("video_clips", "Execute scheduled Blender, Three.js and Wan clips per storyboard shot",
        video_cmd, hybrid_inputs,
        [p("video_manifest.json")] if video_cmd else [],
        video_generation_dependencies)
    add("video_localize", "Download successful generated clips into local project storage",
        [python, "-m", "generation.video_asset_bridge", p("video_manifest.json"),
         "--server", server, "--output-dir", p("video_assets"),
         "--output-manifest", p("video_manifest_local.json")],
        [p("video_manifest.json")], [p("video_manifest_local.json")], ["video_clips"])
    add("video_qc", "Inspect local video files and stream metadata",
        [python, "-m", "quality.video_qc", p("video_manifest_local.json"), "--base-dir", ".",
         "--output", p("video_qc_report.json")],
        [p("video_manifest_local.json")], [p("video_qc_report.json")], ["video_localize"])
    add("video_review", "Create human-gated video review and regeneration queue",
        [python, "-m", "quality.review", p("video_manifest_local.json"), p("video_qc_report.json"),
         "--max-attempts", "2", "--output", p("video_review_package.json")],
        [p("video_manifest_local.json"), p("video_qc_report.json")],
        [p("video_review_package.json")], ["video_qc"])
    add("video_analysis_manifest", "Prepare localized clips and expected subjects for temporal analysis",
        [python, "-m", "quality.video_manifest", p("video_manifest_local.json"),
         p("storyboard/shots.json"), "--reference-assets", p("character_reference_map.json"),
         "--output", p("video_analysis_manifest.json")],
        [p("video_manifest_local.json"), p("storyboard/shots.json"), p("character_reference_map.json")],
        [p("video_analysis_manifest.json")], ["video_localize"])
    video_qa_dependencies = ["video_review", "shot_visual_qc"]
    video_qa_inputs = [p("video_review_package.json"), p("shot_visual_qc_report.json")]
    if project.get("enable_temporal_qc"):
        add("temporal_qc", "Analyze sampled video frames for abrupt changes and freeze stretches",
            [python, "-m", "quality.temporal_consistency", p("video_analysis_manifest.json"),
             "--base-dir", ".", "--output", p("temporal_consistency_report.json")],
            [p("video_analysis_manifest.json")], [p("temporal_consistency_report.json")],
            ["video_analysis_manifest"])
        video_qa_dependencies.append("temporal_qc")
        video_qa_inputs.append(p("temporal_consistency_report.json"))
    if project.get("video_understanding_checkpoint"):
        add("semantic_video_qc", "Compare sampled video frames with approved visual references",
            [python, "-m", "quality.video_understanding", p("video_analysis_manifest.json"),
             "--checkpoint", project["video_understanding_checkpoint"],
             "--model", project.get("openclip_model", "ViT-B-32"),
             "--device", project.get("openclip_device", "cpu"),
             "--output", p("video_understanding_report.json")],
            [p("video_analysis_manifest.json"), project["video_understanding_checkpoint"]],
            [p("video_understanding_report.json")], ["video_analysis_manifest"])
        video_qa_dependencies.append("semantic_video_qc")
        video_qa_inputs.append(p("video_understanding_report.json"))
    if project.get("character_detections"):
        add("character_tracking_qc", "Associate supplied character detections across sampled frames",
            [python, "-m", "quality.character_tracking", project["character_detections"],
             "--output", p("character_tracking_report.json")],
            [project["character_detections"]], [p("character_tracking_report.json")], ["video_localize"])
        video_qa_dependencies.append("character_tracking_qc")
        video_qa_inputs.append(p("character_tracking_report.json"))
    if project.get("face_identity_input") and project.get("yunet_model") and project.get("face_embedder_module"):
        add("face_identity_qc", "Match detected faces against approved local character portraits",
            [python, "-m", "quality.face_identity", project["face_identity_input"],
             "--yunet-model", project["yunet_model"],
             "--embedder-module", project["face_embedder_module"],
             "--output", p("face_identity_report.json")],
            [project["face_identity_input"], project["yunet_model"]],
            [p("face_identity_report.json")], ["video_localize"])
        video_qa_dependencies.append("face_identity_qc")
        video_qa_inputs.append(p("face_identity_report.json"))
    if project.get("semantic_visual_input") and project.get("openclip_checkpoint"):
        add("semantic_visual_qc", "Compare generated stills against approved visual references",
            [python, "-m", "quality.semantic_consistency", project["semantic_visual_input"],
             "--checkpoint", project["openclip_checkpoint"],
             "--model", project.get("openclip_model", "ViT-B-32"),
             "--device", project.get("openclip_device", "cpu"),
             "--output", p("semantic_visual_report.json")],
            [project["semantic_visual_input"], project["openclip_checkpoint"]],
            [p("semantic_visual_report.json")], ["reference_bridge"])
        video_qa_dependencies.append("semantic_visual_qc")
        video_qa_inputs.append(p("semantic_visual_report.json"))
    continuity_qc_cmd = [python, "-m", "quality.scene_continuity_qc",
        p("storyboard/shots.json"), p("scene_continuity_manifest.json"),
        p("video_manifest_local.json"), p("video_qc_report.json"),
        "--width", str(aspect["video"]["width"]),
        "--height", str(aspect["video"]["height"]), "--fps", str(aspect["fps"]),
        "--output", p("scene_continuity_qc_report.json")]
    continuity_qc_inputs = [p("storyboard/shots.json"), p("scene_continuity_manifest.json"),
                            p("video_manifest_local.json"), p("video_qc_report.json")]
    continuity_qc_dependencies = ["video_qc", "video_analysis_manifest"]
    if project.get("enable_temporal_qc"):
        continuity_qc_cmd += ["--temporal-report", p("temporal_consistency_report.json")]
        continuity_qc_inputs.append(p("temporal_consistency_report.json"))
        continuity_qc_dependencies.append("temporal_qc")
    if project.get("video_understanding_checkpoint"):
        continuity_qc_cmd += ["--semantic-report", p("video_understanding_report.json")]
        continuity_qc_inputs.append(p("video_understanding_report.json"))
        continuity_qc_dependencies.append("semantic_video_qc")
    if project.get("face_identity_input") and project.get("yunet_model") and project.get("face_embedder_module"):
        continuity_qc_cmd += ["--face-report", p("face_identity_report.json")]
        continuity_qc_inputs.append(p("face_identity_report.json"))
        continuity_qc_dependencies.append("face_identity_qc")
    if project.get("character_detections"):
        continuity_qc_cmd += ["--tracking-report", p("character_tracking_report.json")]
        continuity_qc_inputs.append(p("character_tracking_report.json"))
        continuity_qc_dependencies.append("character_tracking_qc")
    if project.get("region_consistency_input") and project.get("region_feature_provider_module"):
        region_report_path = p("region_consistency_report.json")
        region_command = [python, "-m", "quality.region_consistency",
            project["region_consistency_input"], "--provider-module",
            project["region_feature_provider_module"], "--provider-factory",
            project.get("region_feature_provider_factory", "create_provider"),
            "--base-dir", ".", "--output", region_report_path]
        add("region_consistency_qc", "Compare approved face, wardrobe, hairstyle, prop and environment regions",
            region_command, [project["region_consistency_input"]],
            [region_report_path], ["video_localize"])
        continuity_qc_cmd += ["--region-report", region_report_path]
        continuity_qc_inputs.append(region_report_path)
        continuity_qc_dependencies.append("region_consistency_qc")
    if project.get("film_continuity_input"):
        film_report_path = p("film_continuity_report.json")
        add("film_continuity_qc", "Audit observed character, wardrobe, prop and environment state across ordered shots",
            [python, "-m", "quality.film_continuity", project["film_continuity_input"],
             "--output", film_report_path],
            [project["film_continuity_input"]], [film_report_path], ["video_localize"])
        continuity_qc_cmd += ["--film-report", film_report_path]
        continuity_qc_inputs.append(film_report_path)
        continuity_qc_dependencies.append("film_continuity_qc")
    for option, config_key, report_name in (
        ("--region-report", "region_consistency_report", "region_consistency_report.json"),
        ("--film-report", "film_continuity_report", "film_continuity_report.json"),
    ):
        if config_key == "region_consistency_report" and project.get("region_consistency_input") and project.get("region_feature_provider_module"):
            continue
        if config_key == "film_continuity_report" and project.get("film_continuity_input"):
            continue
        configured_path = project.get(config_key)
        if configured_path:
            continuity_qc_cmd += [option, configured_path]
            continuity_qc_inputs.append(configured_path)
    add("scene_continuity_qc", "Validate shared scene locks, cross-engine shot metadata, boundaries and configured visual-analysis evidence",
        continuity_qc_cmd, continuity_qc_inputs,
        [p("scene_continuity_qc_report.json")], continuity_qc_dependencies)
    add("shot_repair_plan", "Plan bounded corrections for only affected shots; never launch render jobs",
        [python, "-m", "quality.shot_repair_planner", p("scene_continuity_qc_report.json"),
         p("video_manifest_local.json"), "--max-attempts", str(project.get("shot_repair_max_attempts", 2)),
         "--fail-on-blocked", "--output", p("shot_repair_plan.json")],
        [p("scene_continuity_qc_report.json"), p("video_manifest_local.json")],
        [p("shot_repair_plan.json")], ["scene_continuity_qc"])
    video_qa_dependencies.append("scene_continuity_qc")
    video_qa_dependencies.append("shot_repair_plan")
    video_qa_inputs.append(p("scene_continuity_qc_report.json"))
    video_qa_inputs.append(p("shot_repair_plan.json"))
    add("video_approval", "Human approval of generated clips, automated QC and any proposed shot repairs",
        None, video_qa_inputs, [], video_qa_dependencies,
        project.get("video_approval_file", "approvals/video-clips.json"))

    voice_cast = project.get("approved_voice_cast")
    voice_dependency = "creative_approval"
    if project.get("voice_catalog"):
        voice_cast = p("approved_voice_cast.json")
        add("voice_cast_recommendations", "Rank local TTS voices for each screenplay character",
            [python, "-m", "voice.casting", p("storyboard/voice_briefs.json"),
             project["voice_catalog"], "--output", p("voice_cast_recommendations.json")],
            [p("storyboard/voice_briefs.json"), project["voice_catalog"]],
            [p("voice_cast_recommendations.json")], ["creative_approval"])
        voice_approval_file = project.get("voice_approval_file", "approvals/voice-cast.json")
        add("voice_cast_approval", "Apply human audition decisions to character voice assignments",
            [python, "-m", "voice.approve_cast", p("voice_cast_recommendations.json"),
             voice_approval_file, "--output", voice_cast],
            [p("voice_cast_recommendations.json")],
            [voice_cast], ["voice_cast_recommendations"], voice_approval_file)
        voice_dependency = "voice_cast_approval"
    tts_cmd = None
    tts_inputs = [p("storyboard/scenes.json")]
    if voice_cast:
        tts_inputs.append(voice_cast)
        tts_cmd = [python, "-m", "voice.synthesis", p("storyboard/scenes.json"),
                   voice_cast, "--backend", tts_backend,
                   "--output-dir", p("dialogue_audio"),
                   "--manifest", p("dialogue_audio_manifest.json")]
        if tts_backend == "piper":
            tts_cmd += ["--piper-executable", project.get("piper_executable", "piper")]
    add("voice_synthesis", "Synthesize dialogue with stable approved character voice IDs",
        tts_cmd, tts_inputs, [p("dialogue_audio_manifest.json")] if tts_cmd else [],
        [voice_dependency])

    catalog = project.get("audio_asset_catalog")
    sound_cmd = None
    sound_inputs = [p("storyboard/scenes.json"), p("storyboard/shots.json")]
    if catalog:
        sound_inputs.append(catalog)
        sound_cmd = [python, "-m", "audio.sound_design", p("storyboard/scenes.json"),
                     p("storyboard/shots.json"), catalog, "--output", p("sound_design_plan.json")]
    add("sound_design", "Match scene music, ambience and sound effects to licensed local catalog",
        sound_cmd, sound_inputs, [p("sound_design_plan.json")] if sound_cmd else [],
        ["creative_approval"])

    sound_plan = p("sound_design_plan.json")
    audio_generation = project.get("generate_missing_audio", False)
    if audio_generation:
        generated_plan = p("generated_sound_design_plan.json")
        gen_cmd = [project.get("moss_python", python), "-m", "audio.generative", sound_plan,
                   "--output-dir", p("generated_audio"), "--output-plan", generated_plan,
                   "--backend", project.get("sfx_backend", "moss"),
                   "--device", project.get("sfx_device", "cuda"),
                   "--dtype", project.get("sfx_dtype", "float16"),
                   "--music-backend", project.get("music_backend", "acestep"),
                   "--acestep-server", project.get("acestep_server", "http://127.0.0.1:8001")]
        if project.get("allow_acestep_model_download", False) is True:
            gen_cmd.append("--allow-acestep-model-download")
        add("sound_generation", "Generate unmatched sound effects, ambience and instrumental score",
            gen_cmd, [sound_plan], [generated_plan], ["sound_design"])
        sound_plan = generated_plan
        timeline_dependency = "sound_generation"
    else:
        timeline_dependency = "sound_design"

    timeline_cmd = [python, "-m", "audio.timeline", p("storyboard/scenes.json"),
                    p("storyboard/shots.json"), p("dialogue_audio_manifest.json"),
                    "--sound-design-plan", sound_plan, "--output", p("audio_timeline.json")]
    add("audio_timeline", "Synchronize dialogue, music, ambience and sound-effect events",
        timeline_cmd, [p("storyboard/scenes.json"), p("storyboard/shots.json"),
                       p("dialogue_audio_manifest.json"), sound_plan],
        [p("audio_timeline.json")], ["voice_synthesis", timeline_dependency])
    add("audio_mix", "Mix character dialogue, score and effects with ducking and loudness control",
        [python, "-m", "audio.mixer", p("audio_timeline.json"),
         "--output", p("final_audio.wav"), "--strict-assets"],
        [p("audio_timeline.json")], [p("final_audio.wav")], ["audio_timeline"])
    add("audio_qc_manifest", "Build audio asset QC manifest from synchronized timeline",
        [python, "-m", "audio.qc_manifest", p("audio_timeline.json"),
         "--output", p("audio_qc_manifest.json")],
        [p("audio_timeline.json")], [p("audio_qc_manifest.json")], ["audio_timeline"])
    add("audio_qc", "Inspect generated audio streams, duration and level warnings",
        [python, "-m", "quality.audio_qc", p("audio_qc_manifest.json"),
         "--base-dir", ".", "--output", p("audio_qc_report.json")],
        [p("audio_qc_manifest.json")], [p("audio_qc_report.json")], ["audio_mix", "audio_qc_manifest"])
    add("audio_approval", "Human listening approval of final dialogue and sound mix",
        None, [p("audio_qc_report.json"), p("final_audio.wav")], [],
        ["audio_qc"], project.get("audio_approval_file", "approvals/audio-master.json"))

    assemble_cmd = None
    if video_backend == "comfyui-workflow" and video_cmd is not None:
        assemble_cmd = [python, "-m", "production.assembly", p("storyboard/shots.json"),
                        p("video_manifest_local.json"), "--audio", p("final_audio.wav"),
                        "--timeline", p("audio_timeline.json"), "--output", p("final_film.mp4"),
                        "--width", str(aspect["width"]), "--height", str(aspect["height"]),
                        "--fps", str(aspect["fps"])]
    add("film_assembly", "Assemble reviewed real shot clips, audio master and subtitles",
        assemble_cmd, [p("storyboard/shots.json"), p("video_manifest_local.json"),
                       p("final_audio.wav"), p("audio_timeline.json")],
        [p("final_film.mp4"), p("final_film.srt")] if assemble_cmd else [],
        ["video_approval", "audio_approval"])
    export_cmd = None
    if assemble_cmd:
        export_cmd = [python, "-m", "production.exports", p("final_film.mp4"),
                      "--output-dir", p("exports"), "--fit", "pad"]
    add("platform_exports", "Render landscape, vertical and square delivery masters",
        export_cmd, [p("final_film.mp4")] if export_cmd else [],
        [p("exports/landscape_1080p.mp4"), p("exports/vertical_1080p.mp4"),
         p("exports/square_1080p.mp4")] if export_cmd else [], ["film_assembly"])

    delivery_input = project.get("delivery_manifest_input")
    delivery_cmd = None
    if delivery_input:
        delivery_cmd = [python, "-m", "production.delivery", delivery_input,
                        "--base-dir", ".", "--output", p("delivery_manifest.json")]
    add("delivery_package", "Verify final assets, provenance metadata and SHA-256 hashes",
        delivery_cmd, [delivery_input] if delivery_input else [],
        [p("delivery_manifest.json")] if delivery_cmd else [],
        ["platform_exports"] if export_cmd else ["audio_qc"])

    return {"schema_version": "1.0.0", "project_id": project["project_id"],
            "workflow_type": "integrated_ai_video_production",
            "execution_policy": "dependency_aware_human_gated",
            "backends": {"image": image_backend, "video": video_backend, "tts": tts_backend},
            "aspect_ratio": aspect,
            "video_quality_mode": video_quality_mode,
            "stages": stages,
            "notes": ["Mock backends validate wiring only and cannot produce a renderable film.",
                      "Character reference and video approval files are explicit human gates.",
                      "Voice synthesis requires an approved voice-cast JSON with status=approved for every character.",
                      "Local ComfyUI video generation requires a compatible workflow template with reference-image bindings.",
                      "Missing optional configuration leaves a stage in needs_configuration rather than inventing inputs."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build an integrated AI Video Production Studio workflow.")
    parser.add_argument("project_config", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/integrated_workflow.json"))
    args = parser.parse_args()
    project = json.loads(args.project_config.read_text(encoding="utf-8"))
    workflow = build_workflow(project)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(workflow, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    configured = sum(bool(stage.get("command")) for stage in workflow["stages"])
    print(f"Built {len(workflow['stages'])} production stages; {configured} have executable commands.")
    print(f"Workflow saved to {args.output}")


if __name__ == "__main__":
    main()
