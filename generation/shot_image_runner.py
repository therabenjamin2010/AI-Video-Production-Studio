"""Generate one storyboard keyframe image request for every shot."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from generation.comfyui import ComfyUIImageAdapter
from generation.image import ImageGenerationAdapter, ImageGenerationRequest
from generation.mock_image import MockImageAdapter
from generation.runner import run_image_generation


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


def _approved_lock_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return ", ".join(str(item).strip() for item in value if isinstance(item, str) and item.strip())
    return ""


def _shot_continuity_guidance(shot: dict[str, Any], characters: dict[str, dict[str, Any]],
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


"""Generate one storyboard keyframe image request for every shot."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from generation.comfyui import ComfyUIImageAdapter
from generation.image import ImageGenerationAdapter, ImageGenerationRequest
from generation.mock_image import MockImageAdapter
from generation.runner import run_image_generation


def build_shot_image_plan(shots_document: Any, width: int = 1024, height: int = 576,
                          reference_map: dict[str, str] | None = None,
                          character_bibles: Any = None,
                          environment_bibles: Any = None) -> dict[str, Any]:
    shots = shots_document.get("shots") if isinstance(shots_document, dict) else shots_document
    if not isinstance(shots, list):
        raise ValueError("shots input must be a list or an object containing a shots list")
    reference_map = reference_map or {}
    characters_by_id = _bible_index(character_bibles, "characters", "character_id")
    environments_by_id = _bible_index(environment_bibles, "environments", "location_id")
    assets, seen = [], set()
    project_id = None
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError("each shot must be an object")
        shot_id = shot.get("shot_id")
        if not isinstance(shot_id, str) or not shot_id.strip():
            raise ValueError("every shot must contain a non-empty shot_id")
        if shot_id in seen:
            raise ValueError(f"duplicate shot_id: {shot_id}")
        seen.add(shot_id)
        current_project = shot.get("project_id")
        if not isinstance(current_project, str) or not current_project.strip():
            raise ValueError(f"shot {shot_id} must contain project_id")
        if project_id is None:
            project_id = current_project
        elif project_id != current_project:
            raise ValueError("all shots in one keyframe plan must belong to the same project")
        generation = shot.get("generation", {})
        camera = shot.get("camera", {})
        continuity = shot.get("continuity", {})
        prompt = generation.get("image_prompt") or shot.get("visual_action", "")
        camera_description = ", ".join(
            str(camera.get(key, "")) for key in ("shot_size", "angle", "movement") if camera.get(key)
        )
        if camera_description:
            prompt = f"{prompt} Camera composition: {camera_description}."
        continuity_text = _shot_continuity_guidance(shot, characters_by_id, environments_by_id)
        if continuity_text:
            prompt = f"{prompt} Preserve these approved visual continuity locks exactly: {continuity_text}."
        character_ids = continuity.get("character_ids", []) or []
        if not isinstance(character_ids, list) or any(not isinstance(item, str) or not item.strip() for item in character_ids):
            raise ValueError(f"shot {shot_id} continuity.character_ids must be a list of non-empty IDs")
        location_id = continuity.get("location_id")
        explicit_reference = generation.get("reference_image_filename")
        character_candidates = [
            {"subject_id": subject_id, "filename": reference_map[subject_id]}
            for subject_id in character_ids if subject_id in reference_map
        ]
        environment_candidate = (
            {"subject_id": location_id, "filename": reference_map[location_id]}
            if isinstance(location_id, str) and location_id in reference_map else None
        )
        ref_filename = explicit_reference
        reference_source = "explicit_shot" if explicit_reference else None
        if not ref_filename and character_candidates:
            ref_filename = character_candidates[0]["filename"]
            reference_source = "character_master"
        if not ref_filename and environment_candidate:
            ref_filename = environment_candidate["filename"]
            reference_source = "environment_master"
        missing_character_ids = [subject_id for subject_id in character_ids if subject_id not in reference_map]
        multi_character_conditioning = len(character_ids) > 1
        reference_audit = {
            "shot_id": shot_id,
            "character_ids": character_ids,
            "available_character_references": character_candidates,
            "missing_character_reference_ids": missing_character_ids,
            "environment_reference": environment_candidate,
            "selected_reference_filename": ref_filename,
            "selected_reference_source": reference_source,
            "requires_multi_image_conditioning": multi_character_conditioning and len(character_candidates) > 1,
            "status": "missing_character_references" if missing_character_ids else (
                "multi_character_single_reference_limit" if multi_character_conditioning and len(character_candidates) > 1
                else ("ready" if ref_filename else "no_reference_available")
            ),
        }
        assets.append({
            "asset_id": f"keyframe-{shot_id}",
            "subject_type": "shot",
            "subject_id": shot_id,
            "prompt": prompt,
            "negative_prompt": generation.get("negative_prompt", ""),
            "input_reference_asset_ids": list(generation.get("reference_asset_ids", [])),
            "reference_image_filename": ref_filename,
            "reference_image_source": reference_source,
            "reference_audit": reference_audit,
            "consistency_profile_id": generation.get("consistency_profile_id"),
        })
    return {
        "project_id": project_id or "empty-project",
        "assets": assets,
        "reference_audit": [asset["reference_audit"] for asset in assets],
        "reference_audit_summary": {
            "shot_count": len(assets),
            "shots_missing_character_references": sum(bool(asset["reference_audit"]["missing_character_reference_ids"]) for asset in assets),
            "shots_requiring_multi_image_conditioning": sum(bool(asset["reference_audit"]["requires_multi_image_conditioning"]) for asset in assets),
            "shots_without_any_reference": sum(not asset["reference_audit"]["selected_reference_filename"] for asset in assets),
        },
    }


def validate_reference_audit(audit: dict[str, Any]) -> list[str]:
    """Return actionable continuity blockers without pretending to verify image identity."""
    blockers = []
    for item in audit.get("reference_audit", []):
        shot_id = item.get("shot_id", "unknown-shot")
        missing = item.get("missing_character_reference_ids", [])
        if missing:
            blockers.append(f"{shot_id}: missing character references: {', '.join(missing)}")
        if item.get("requires_multi_image_conditioning"):
            blockers.append(f"{shot_id}: multiple character references are available, but this backend accepts one image")
        if not item.get("selected_reference_filename"):
            blockers.append(f"{shot_id}: no conditioning reference image is available")
    return blockers


def run_shot_image_generation(shots_document: Any, adapter: ImageGenerationAdapter,
                              width: int = 1024, height: int = 576,
                              reference_map: dict[str, str] | None = None,
                              character_bibles: Any = None,
                              environment_bibles: Any = None,
                              strict_continuity: bool = False) -> dict[str, Any]:
    plan = build_shot_image_plan(shots_document, width, height, reference_map,
                                 character_bibles, environment_bibles)
    blockers = validate_reference_audit(plan)
    if strict_continuity and blockers:
        raise ValueError("strict continuity preflight failed: " + " | ".join(blockers))
    manifest = run_image_generation(plan, adapter, width, height)
    manifest["reference_audit"] = plan["reference_audit"]
    manifest["reference_audit_summary"] = plan["reference_audit_summary"]
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate one still keyframe per storyboard shot.")
    parser.add_argument("shots", type=Path)
    parser.add_argument("--backend", choices=("mock", "comfyui"), default="mock")
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--checkpoint", default="")
    parser.add_argument("--steps", type=int, default=24)
    parser.add_argument("--cfg", type=float, default=7.0)
    parser.add_argument("--width", type=int, default=1024)
    parser.add_argument("--height", type=int, default=576)
    parser.add_argument("--reference-map", type=Path)
    parser.add_argument("--character-bibles", type=Path, help="Character bible JSON from the storyboard stage")
    parser.add_argument("--environment-bibles", type=Path, help="Environment bible JSON from the storyboard stage")
    parser.add_argument("--strict-continuity", action="store_true", help="Stop before generation when references are missing or multi-image conditioning is required")
    parser.add_argument("--output", type=Path, default=Path("build/keyframe_manifest.json"))
    args = parser.parse_args()
    shots = json.loads(args.shots.read_text(encoding="utf-8"))
    reference_doc = json.loads(args.reference_map.read_text(encoding="utf-8")) if args.reference_map else None
    reference_map = reference_doc.get("reference_map", reference_doc) if reference_doc else None
    character_bibles = json.loads(args.character_bibles.read_text(encoding="utf-8")) if args.character_bibles else None
    environment_bibles = json.loads(args.environment_bibles.read_text(encoding="utf-8")) if args.environment_bibles else None
    adapter: ImageGenerationAdapter = MockImageAdapter() if args.backend == "mock" else ComfyUIImageAdapter(
        server=args.server, checkpoint=args.checkpoint, steps=args.steps, cfg=args.cfg
    )
    manifest = run_shot_image_generation(
        shots, adapter, args.width, args.height, reference_map,
        character_bibles, environment_bibles, args.strict_continuity
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Processed {manifest['request_count']} shot keyframe(s) using {adapter.name}.")


if __name__ == "__main__":
    main()
shots_document: Any, width: int = 1024, height: int = 576,
                          reference_map: dict[str, str] | None = None) -> dict[str, Any]:
    shots = shots_document.get("shots") if isinstance(shots_document, dict) else shots_document
    if not isinstance(shots, list):
        raise ValueError("shots input must be a list or an object containing a shots list")
    reference_map = reference_map or {}
    assets, seen = [], set()
    project_id = None
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError("each shot must be an object")
        shot_id = shot.get("shot_id")
        if not isinstance(shot_id, str) or not shot_id.strip():
            raise ValueError("every shot must contain a non-empty shot_id")
        if shot_id in seen:
            raise ValueError(f"duplicate shot_id: {shot_id}")
        seen.add(shot_id)
        current_project = shot.get("project_id")
        if not isinstance(current_project, str) or not current_project.strip():
            raise ValueError(f"shot {shot_id} must contain project_id")
        if project_id is None:
            project_id = current_project
        elif project_id != current_project:
            raise ValueError("all shots in one keyframe plan must belong to the same project")
        generation = shot.get("generation", {})
        camera = shot.get("camera", {})
        continuity = shot.get("continuity", {})
        prompt = generation.get("image_prompt") or shot.get("visual_action", "")
        camera_description = ", ".join(
            str(camera.get(key, "")) for key in ("shot_size", "angle", "movement") if camera.get(key)
        )
        if camera_description:
            prompt = f"{prompt} Camera composition: {camera_description}."
        ref_filename = generation.get("reference_image_filename")
        if not ref_filename:
            for subject_id in continuity.get("character_ids", []):
                if subject_id in reference_map:
                    ref_filename = reference_map[subject_id]
                    break
            if not ref_filename and continuity.get("location_id") in reference_map:
                ref_filename = reference_map[continuity["location_id"]]
        assets.append({
            "asset_id": f"keyframe-{shot_id}",
            "subject_type": "shot",
            "subject_id": shot_id,
            "prompt": prompt,
            "negative_prompt": generation.get("negative_prompt", ""),
            "input_reference_asset_ids": list(generation.get("reference_asset_ids", [])),
            "reference_image_filename": ref_filename,
            "consistency_profile_id": generation.get("consistency_profile_id"),
        })
    return {"project_id": project_id or "empty-project", "assets": assets}


def run_shot_image_generation(shots_document: Any, adapter: ImageGenerationAdapter,
                              width: int = 1024, height: int = 576,
                              reference_map: dict[str, str] | None = None) -> dict[str, Any]:
    plan = build_shot_image_plan(shots_document, width, height, reference_map)
    return run_image_generation(plan, adapter, width, height)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate one still keyframe per storyboard shot.")
    parser.add_argument("shots", type=Path)
    parser.add_argument("--backend", choices=("mock", "comfyui"), default="mock")
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--checkpoint", default="")
    parser.add_argument("--steps", type=int, default=24)
    parser.add_argument("--cfg", type=float, default=7.0)
    parser.add_argument("--width", type=int, default=1024)
    parser.add_argument("--height", type=int, default=576)
    parser.add_argument("--reference-map", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/keyframe_manifest.json"))
    args = parser.parse_args()
    shots = json.loads(args.shots.read_text(encoding="utf-8"))
    reference_doc = json.loads(args.reference_map.read_text(encoding="utf-8")) if args.reference_map else None
    reference_map = reference_doc.get("reference_map", reference_doc) if reference_doc else None
    adapter: ImageGenerationAdapter = MockImageAdapter() if args.backend == "mock" else ComfyUIImageAdapter(
        server=args.server, checkpoint=args.checkpoint, steps=args.steps, cfg=args.cfg
    )
    manifest = run_shot_image_generation(
        shots, adapter, args.width, args.height, reference_map
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Processed {manifest['request_count']} shot keyframe(s) using {adapter.name}.")


if __name__ == "__main__":
    main()
