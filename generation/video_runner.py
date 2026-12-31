"""Build and execute one video-generation job per storyboard shot."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from production.video_quality import apply_video_quality_profile
from production.pre_generation_readiness import assess_pre_generation_readiness
from production.blender_preview_handoff import build_blender_preview_handoff

from generation.video import (
    ComfyUIWorkflowVideoAdapter, MockVideoAdapter, VideoGenerationAdapter,
    VideoGenerationRequest,
)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", value.lower()).strip("-") or "shot"


def _bible_index(document: Any, collection_key: str, id_key: str) -> dict[str, dict[str, Any]]:
    if document is None:
        return {}
    records = document.get(collection_key, []) if isinstance(document, dict) and collection_key in document else document
    if isinstance(records, dict):
        records = list(records.values())
    if not isinstance(records, list):
        raise ValueError(f"{collection_key} bible input must be a list or an object containing a list")
    indexed = {}
    for record in records:
        if not isinstance(record, dict):
            raise ValueError(f"every {collection_key} bible record must be an object")
        entity_id = record.get(id_key)
        if not isinstance(entity_id, str) or not entity_id.strip():
            raise ValueError(f"every {collection_key} bible record must contain {id_key}")
        if entity_id in indexed:
            raise ValueError(f"duplicate {collection_key} bible ID: {entity_id}")
        indexed[entity_id] = record
    return indexed


def _continuity_seed(project_id: str, scene_id: str, continuity: dict[str, Any],
                     generation: dict[str, Any], fallback_seed: int | None) -> int:
    """Return a repeatable latent seed for shots sharing a continuity group.

    Explicit per-shot seeds win; an explicit project-level seed remains the
    caller's override. Otherwise, derive a stable seed from scene and subject
    identity so reruns and adjacent shots do not receive time-based seeds.
    """
    explicit = generation.get("seed")
    if explicit is not None:
        if isinstance(explicit, bool) or not isinstance(explicit, int) or explicit < 0:
            raise ValueError("shot generation seed must be a non-negative integer")
        return explicit
    if fallback_seed is not None:
        return fallback_seed
    profile_id = continuity.get("consistency_profile_id") or generation.get("consistency_profile_id")
    character_ids = sorted(item for item in (continuity.get("character_ids") or []) if isinstance(item, str))
    location_id = continuity.get("location_id") or ""
    group = profile_id or "|".join((project_id, scene_id, ",".join(character_ids), str(location_id)))
    digest = hashlib.sha256(group.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % (2**31)


def _approved_lock_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return ", ".join(str(item).strip() for item in value if isinstance(item, str) and item.strip())
    return ""


def _continuity_guidance(shot: dict[str, Any], characters: dict[str, dict[str, Any]],
                         environments: dict[str, dict[str, Any]]) -> str:
    continuity = shot.get("continuity") or {}
    parts = []
    for character_id in continuity.get("character_ids", []) or []:
        record = characters.get(character_id)
        if not record or record.get("status") != "approved":
            continue
        visual = record.get("visual_identity") or {}
        attributes = []
        for field, label in (("age_appearance", "age"), ("build", "build"), ("face", "face"),
                             ("hair", "hair"), ("wardrobe_baseline", "wardrobe"),
                             ("color_palette", "palette"), ("locked_attributes", "locked traits")):
            detail = _approved_lock_text(visual.get(field))
            if detail:
                attributes.append(f"{label}: {detail}")
        if attributes:
            parts.append(f"{record.get('display_name') or character_id} ({'; '.join(attributes)})")
    location_id = continuity.get("location_id")
    environment = environments.get(location_id) if location_id else None
    if environment and environment.get("status") == "approved":
        visual = environment.get("environment_identity") or {}
        attributes = []
        for field, label in (("interior_exterior", "setting"), ("architecture", "architecture"),
                             ("layout", "layout"), ("materials", "materials"),
                             ("lighting_baseline", "lighting"), ("weather_baseline", "weather"),
                             ("color_palette", "palette"), ("locked_attributes", "locked traits")):
            detail = _approved_lock_text(visual.get(field))
            if detail:
                attributes.append(f"{label}: {detail}")
        if attributes:
            parts.append(f"Environment {environment.get('display_name') or location_id} ({'; '.join(attributes)})")
    return " | ".join(parts)[:2500]


def _validate_required_blender_controls(shots_document: Any, control_video_map: dict[str, Any]) -> dict[str, Any]:
    """Require a validated VACE preview only for shots explicitly routed through 3D."""
    shots = shots_document.get("shots") if isinstance(shots_document, dict) else shots_document
    if not isinstance(shots, list):
        raise ValueError("shots input must be a list or an object containing a shots list")
    if not isinstance(control_video_map, dict):
        raise ValueError("control_video_map must be an object")
    missing = []
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError("each shot must be an object")
        requirements = shot.get("production_requirements", {})
        if not isinstance(requirements, dict):
            raise ValueError("production_requirements must be an object")
        requires_3d = any(value is True for value in requirements.values()) or bool(shot.get("reusable_3d_asset_ids", []))
        if requires_3d and shot.get("shot_id") not in control_video_map:
            missing.append(shot.get("shot_id", "<unknown>"))
    if missing:
        raise ValueError("3D-routed shots are missing validated Blender control previews: " + ", ".join(missing))
    return control_video_map


def build_video_requests(shots_document: Any, width: int = 832, height: int = 480,
                         fps: int = 24, seed: int | None = None,
                         reference_map: dict[str, str] | None = None,
                         shot_reference_map: dict[str, str] | None = None,
                         quality_mode: str = "balanced",
                         reference_image_path: str | None = None,
                         character_bibles: Any = None,
                         environment_bibles: Any = None,
                         control_video_map: dict[str, Any] | None = None) -> list[VideoGenerationRequest]:
    """Create deterministic clip jobs from the project's shots.json array."""
    shots = shots_document.get("shots") if isinstance(shots_document, dict) else shots_document
    if not isinstance(shots, list):
        raise ValueError("shots input must be a list or an object containing a shots list")
    reference_map = reference_map or {}
    shot_reference_map = shot_reference_map or {}
    control_video_map = control_video_map or {}
    characters_by_id = _bible_index(character_bibles, "characters", "character_id")
    environments_by_id = _bible_index(environment_bibles, "environments", "location_id")
    requests, seen = [], set()
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError("each shot must be an object")
        shot_id, project_id, scene_id = shot.get("shot_id"), shot.get("project_id"), shot.get("scene_id")
        for field, value in (("shot_id", shot_id), ("project_id", project_id), ("scene_id", scene_id)):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"every shot must contain a non-empty {field}")
        if shot_id in seen:
            raise ValueError(f"duplicate shot_id: {shot_id}")
        seen.add(shot_id)
        generation = shot.get("generation", {})
        camera = shot.get("camera", {})
        continuity = shot.get("continuity", {})
        prompt = generation.get("video_prompt") or shot.get("visual_action", "")
        camera_text = ", ".join(str(camera.get(key, "")) for key in ("shot_size", "angle", "movement") if camera.get(key))
        if camera_text:
            prompt = f"{prompt} Camera direction: {camera_text}."
        context = shot.get("continuity_context") or {}
        if context:
            continuity_brief = {
                "scene_lock": context.get("continuity_fingerprint"),
                "characters": context.get("character_ids", []),
                "environment": context.get("environment_id"),
                "lighting": context.get("lighting"),
                "visual_style": context.get("visual_style"),
                "color_palette": context.get("color_palette"),
                "shot_position": f"{context.get('shot_index', 0) + 1}/{context.get('shot_count', 1)}",
                "previous_shot": context.get("previous_shot_id"),
                "next_shot": context.get("next_shot_id"),
                "camera": context.get("camera", {}),
            }
            prompt = (f"{prompt} Maintain the same scene identity and approved visual continuity "
                      f"across adjacent shots. Continuity lock: "
                      f"{json.dumps(continuity_brief, sort_keys=True, ensure_ascii=False)}.")
        continuity_text = _continuity_guidance(shot, characters_by_id, environments_by_id)
        if continuity_text:
            prompt = f"{prompt} Preserve these approved continuity locks exactly: {continuity_text}."
        character_ids = continuity.get("character_ids", [])
        refs = list(generation.get("reference_asset_ids", []))
        explicit_reference = generation.get("reference_image_filename")
        ref_filename = explicit_reference or shot_reference_map.get(shot_id)
        selected_reference_asset_id = None
        reference_source = "explicit_shot" if explicit_reference else ("shot_keyframe" if ref_filename else None)
        if not ref_filename:
            for asset_id in refs:
                if asset_id in reference_map:
                    ref_filename = reference_map[asset_id]
                    selected_reference_asset_id = asset_id
                    reference_source = "shot_asset_id"
                    break
        if not ref_filename:
            for subject_id in character_ids:
                if subject_id in reference_map:
                    ref_filename = reference_map[subject_id]
                    selected_reference_asset_id = subject_id
                    reference_source = "character_master"
                    break
        if not ref_filename:
            location_id = continuity.get("location_id")
            if not location_id:
                # Some storyboard formats keep the location at scene level only.
                scene_record = next((item for item in (shots_document.get("scenes", []) if isinstance(shots_document, dict) else [])
                                     if item.get("scene_id") == scene_id), {})
                location_id = scene_record.get("location_id")
            if location_id in reference_map:
                ref_filename = reference_map[location_id]
                selected_reference_asset_id = location_id
                reference_source = "environment_master"
        # Local paths are fallback candidates, never overrides for a higher-priority
        # shot keyframe or character/environment master already selected by filename.
        selected_reference_path = None
        if not ref_filename and generation.get("reference_image_path"):
            selected_reference_path = generation["reference_image_path"]
            reference_source = "shot_local_image"
        elif not ref_filename and reference_image_path:
            selected_reference_path = reference_image_path
            reference_source = "shared_fallback"
        control_entry = control_video_map.get(shot_id)
        if isinstance(control_entry, str):
            control_entry = {"path": control_entry, "mode": "rgb"}
        if control_entry is not None and (not isinstance(control_entry, dict) or not isinstance(control_entry.get("path"), str)):
            raise ValueError(f"control video map entry for {shot_id} must be a path or an object with path")
        requests.append(VideoGenerationRequest(
            job_id=f"video-{_slug(shot_id)}", project_id=project_id, scene_id=scene_id,
            shot_id=shot_id, prompt=prompt,
            negative_prompt=generation.get("negative_prompt", ""),
            duration_seconds=float(shot.get("duration_seconds", 5.0)),
            width=width, height=height, fps=fps,
            seed=_continuity_seed(project_id, scene_id, continuity, generation, seed),
            reference_asset_ids=tuple(refs), reference_image_filename=ref_filename,
            reference_image_asset_id=selected_reference_asset_id,
            consistency_profile_id=generation.get("consistency_profile_id"), quality_mode=quality_mode,
            reference_image_path=selected_reference_path,
            reference_image_source=reference_source,
            control_video_path=control_entry.get("path") if control_entry else None,
            control_video_source=control_entry.get("source", "blender_preview") if control_entry else None,
            control_video_mode=control_entry.get("mode", "rgb") if control_entry else "rgb",
        ))
        # Local reference paths are resolved by the execution adapter, not by planning.
        # This keeps request construction usable with project-relative paths before
        # the runner's working directory is selected.
        from dataclasses import replace as dataclass_replace
        dataclass_replace(requests[-1], reference_image_path=None).validate()
    return requests


def _assert_maximum_quality_readiness(readiness: dict[str, Any]) -> None:
    """Require measured local workflow readiness before high-cost maximum-mode inference."""
    if not isinstance(readiness, dict):
        raise RuntimeError("Maximum Quality is blocked: readiness assessment is unavailable.")
    stages = readiness.get("stages") or {}
    validation = stages.get("workflow_validation", {}).get("status")
    matching = stages.get("model_matching", {}).get("status")
    hardware = stages.get("hardware_advice", {}).get("status")
    if readiness.get("status") != "smoke_test_passed":
        reasons = readiness.get("blockers") or readiness.get("next_actions") or []
        detail = "; ".join(str(item) for item in reasons[:3])
        raise RuntimeError("Maximum Quality is blocked until local workflow readiness passes"
                           + (f": {detail}" if detail else "."))
    if validation != "passed" or matching != "compatible" or hardware != "measured_gpu_heuristic":
        raise RuntimeError("Maximum Quality is blocked: workflow validation, exact model matching, "
                           "and measured GPU readiness are all required.")


def run_video_generation(shots_document: Any, adapter: VideoGenerationAdapter, **settings: Any) -> dict[str, Any]:
    requests = build_video_requests(shots_document, **settings)
    results = []
    for request in requests:
        try:
            results.append(adapter.generate(request).to_dict())
        except Exception as exc:
            results.append({
                "job_id": request.job_id, "backend": adapter.name, "status": "failed",
                "output_uri": None, "model_name": None, "message": str(exc),
            })
    control_video_audit = [{
        "shot_id": request.shot_id,
        "selected": bool(request.control_video_path or request.control_video_filename),
        "source": request.control_video_source,
        "local_path": request.control_video_path,
        "mode": request.control_video_mode,
        "runtime_file_verification": "adapter_input" if adapter.name == "comfyui-workflow" and request.control_video_path else "not_verified" if request.control_video_path else "missing",
    } for request in requests]
    reference_audit = []
    for request in requests:
        has_selected_reference = bool(request.reference_image_filename or request.reference_image_path)
        selected_asset_id = request.reference_image_asset_id
        unselected_asset_ids = [asset_id for asset_id in request.reference_asset_ids if asset_id != selected_asset_id]
        reference_audit.append({
            "shot_id": request.shot_id,
            "selected": has_selected_reference,
            "source": request.reference_image_source,
            "filename": request.reference_image_filename,
            "local_path": request.reference_image_path,
            "selected_reference_asset_id": selected_asset_id,
            "unselected_reference_asset_ids": unselected_asset_ids,
            "reference_selection_status": (
                "all_declared_assets_selected" if request.reference_asset_ids and not unselected_asset_ids
                else "some_declared_assets_not_conditioned" if unselected_asset_ids and has_selected_reference
                else "no_declared_asset_selected" if request.reference_asset_ids
                else "no_asset_ids_declared"
            ),
            "reference_asset_ids": list(request.reference_asset_ids),
            "asset_id_resolution": (
                "resolved_to_selected_reference"
                if selected_asset_id in request.reference_asset_ids
                else "declared_but_not_selected"
                if request.reference_asset_ids and has_selected_reference
                else "unresolved"
                if request.reference_asset_ids
                else "no_asset_ids_declared"
            ),
            "runtime_file_verification": (
                "adapter_input" if adapter.name == "comfyui-workflow" and has_selected_reference
                else "not_verified" if has_selected_reference else "missing"
            ),
        })
    return {
        "schema_version": "1.0.0", "manifest_type": "shot_video_generation",
        "project_id": requests[0].project_id if requests else None,
        "reference_audit": reference_audit,
        "control_video_audit": control_video_audit,
        "control_video_audit_summary": {"shot_count": len(requests), "shots_with_control_video": sum(item["selected"] for item in control_video_audit)},
        "reference_audit_summary": {
            "shot_count": len(requests),
            "shots_with_selected_reference": sum(item["selected"] for item in reference_audit),
            "shots_without_selected_reference": sum(not item["selected"] for item in reference_audit),
            "shots_with_unselected_reference_assets": sum(bool(item["unselected_reference_asset_ids"]) for item in reference_audit),
            "asset_ids_resolved": sum(item["asset_id_resolution"] == "resolved_to_selected_reference" for item in reference_audit),
            "conditioning_images_per_shot": 1,
        },
        "backend": adapter.name, "request_count": len(requests),
        "succeeded_count": sum(item["status"] == "succeeded" for item in results),
        "simulated_count": sum(item["status"] == "simulated" for item in results),
        "failed_count": sum(item["status"] == "failed" for item in results),
        "requests": [request.to_dict() for request in requests], "results": results,
        "quality_mode": requests[0].quality_mode if requests else None,
        "notes": "Mock execution validates jobs only. Actual video generation requires a compatible local ComfyUI API workflow and its model/custom nodes. Reference selection precedence: explicit shot reference, shot keyframe, first available character master, environment master, shot-local image, then optional shared reference image. The reference audit resolves the first mapped shot reference_asset_id when no higher-priority reference exists; it does not prove visual identity similarity. One conditioning image per shot is supported; the audit records the selected asset ID and any declared asset IDs not conditioned. Character and environment references are not simultaneously conditioned.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate one video clip per storyboard shot.")
    parser.add_argument("shots", type=Path, help="shots.json from storyboard.pipeline")
    parser.add_argument("--backend", choices=("mock", "comfyui-workflow", "svd-xt-diffusers"), default="mock")
    parser.add_argument("--workflow-template", type=Path, help="ComfyUI API workflow template JSON")
    parser.add_argument("--svd-output-dir", type=Path, default=Path("build/video"), help="Output directory for the SVD XT Diffusers adapter")
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--timeout", type=float, default=1800)
    parser.add_argument("--poll-interval", type=float, default=2)
    parser.add_argument("--quality-mode", choices=("balanced", "maximum"), default="balanced")
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--fps", type=int)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--reference-image", type=Path, help="Local reference image uploaded to ComfyUI for I2V workflows")
    parser.add_argument("--blender-preview-manifest", type=Path, help="Blender render manifest supplying MP4 control clips to Wan VACE")
    parser.add_argument("--blender-preview-kind", choices=("camera", "character"), default="camera")
    parser.add_argument("--control-video-mode", choices=("rgb", "depth", "pose", "edge"), default="rgb")
    parser.add_argument("--reference-map", type=Path, help="JSON object mapping character IDs to ComfyUI input filenames")
    parser.add_argument("--shot-reference-map", type=Path, help="JSON object mapping shot IDs to ComfyUI input filenames")
    parser.add_argument("--character-bibles", type=Path, help="Approved character bible JSON from the storyboard stage")
    parser.add_argument("--environment-bibles", type=Path, help="Approved environment bible JSON from the storyboard stage")
    parser.add_argument("--output", type=Path, default=Path("build/video_manifest.json"))
    args = parser.parse_args()
    shots = json.loads(args.shots.read_text(encoding="utf-8"))
    reference_doc = json.loads(args.reference_map.read_text(encoding="utf-8")) if args.reference_map else None
    reference_map = reference_doc.get("reference_map", reference_doc) if reference_doc else None
    shot_reference_doc = json.loads(args.shot_reference_map.read_text(encoding="utf-8")) if args.shot_reference_map else None
    shot_reference_map = shot_reference_doc.get("reference_map", shot_reference_doc) if shot_reference_doc else None
    character_bibles = json.loads(args.character_bibles.read_text(encoding="utf-8")) if args.character_bibles else None
    environment_bibles = json.loads(args.environment_bibles.read_text(encoding="utf-8")) if args.environment_bibles else None
    control_video_map = None
    template = None
    if args.backend == "comfyui-workflow":
        if not args.workflow_template:
            parser.error("--workflow-template is required for --backend comfyui-workflow")
        try:
            template = json.loads(args.workflow_template.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            parser.error(f"Unable to read --workflow-template: {exc}")
    if args.blender_preview_manifest:
        if args.backend != "comfyui-workflow":
            parser.error("Blender MP4 control-video handoff requires --backend comfyui-workflow with a VACE template")
        if not isinstance(template, dict) or template.get("task") != "vace-video-control":
            parser.error("Blender MP4 control-video handoff requires a task='vace-video-control' workflow template")
        try:
            handoff = build_blender_preview_handoff(
                Path.cwd(), str(args.blender_preview_manifest), shots, template,
                preview_kind=args.blender_preview_kind,
            )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            parser.error(f"Blender preview manifest validation failed: {exc}")
        control_video_map = {}
        for shot_id, item in handoff["by_shot"].items():
            selected = next((preview for preview in item["previews"]
                             if preview["kind"] == args.blender_preview_kind), None)
            if selected is None:
                continue
            control_video_map[shot_id] = {
                "path": str((Path.cwd() / selected["path"]).resolve()),
                "mode": args.control_video_mode,
                "source": "blender_" + args.blender_preview_kind + "_animation_preview",
            }
        try:
            control_video_map = _validate_required_blender_controls(shots, control_video_map)
        except ValueError as exc:
            parser.error(str(exc))
    if args.backend == "mock":
        adapter: VideoGenerationAdapter = MockVideoAdapter()
    elif args.backend == "svd-xt-diffusers":
        from generation.svd_xt_adapter import StableVideoDiffusionXTAdapter
        if args.quality_mode == "maximum":
            parser.error("SVD XT Maximum Quality is disabled until a separate higher-quality profile is verified.")
        adapter = StableVideoDiffusionXTAdapter(output_dir=args.svd_output_dir)
    else:
        if template is None:
            if not args.workflow_template:
                parser.error("--workflow-template is required for --backend comfyui-workflow")
            template = json.loads(args.workflow_template.read_text(encoding="utf-8"))
        if args.quality_mode == "maximum":
            template_path = args.workflow_template
            try:
                readiness_template = str(template_path.resolve().relative_to(Path.cwd().resolve()))
            except ValueError:
                parser.error("Maximum Quality requires the workflow template to be inside the active project directory.")
            readiness = assess_pre_generation_readiness(Path.cwd(), readiness_template, args.server)
            _assert_maximum_quality_readiness(readiness)
        adapter = ComfyUIWorkflowVideoAdapter(
            template, server=args.server, timeout=args.timeout, poll_interval=args.poll_interval
        )
    if args.backend == "svd-xt-diffusers":
        if any(value is not None for value in (args.width, args.height, args.fps)) and (args.width, args.height, args.fps) != (1024, 576, 7):
            parser.error("SVD XT pilot profile is fixed at 1024x576 / 7 fps; omit custom dimensions and FPS.")
        profiled = {"width": 1024, "height": 576, "fps": 7, "quality_mode": args.quality_mode}
    else:
        profiled = apply_video_quality_profile(
            {key: value for key, value in {"width": args.width, "height": args.height, "fps": args.fps}.items() if value is not None},
            args.quality_mode,
        )
    manifest = run_video_generation(
        shots, adapter, width=profiled["width"], height=profiled["height"], fps=profiled["fps"],
        seed=args.seed, reference_map=reference_map, shot_reference_map=shot_reference_map,
        quality_mode=args.quality_mode, reference_image_path=str(args.reference_image) if args.reference_image else None,
        character_bibles=character_bibles, environment_bibles=environment_bibles,
        control_video_map=control_video_map,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Processed {manifest['request_count']} shot clip(s): "
          f"{manifest['succeeded_count']} succeeded, {manifest['simulated_count']} simulated, "
          f"{manifest['failed_count']} failed.")


if __name__ == "__main__":
    main()
