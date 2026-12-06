"""Create stable visual-reference asset plans for characters and environments.

This module creates prompts and metadata only. It does not call image models.
"""
from __future__ import annotations

import re
from typing import Any


def _slug(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return value or "item"


def _asset(asset_id: str, project_id: str, subject_type: str, subject_id: str,
           prompt: str, negative_prompt: str, tags: list[str]) -> dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "asset_id": asset_id,
        "project_id": project_id,
        "subject_type": subject_type,
        "subject_id": subject_id,
        "asset_type": "image",
        "reference_kind": "master_reference_sheet",
        "status": "planned",
        "prompt": prompt,
        "negative_prompt": negative_prompt,
        "view_requirements": [],
        "tags": tags,
        "provenance": {"source_type": "generated", "license_status": "unknown",
                       "model_name": "unassigned", "notes": "Prompt plan only; no image has been generated."},
    }


def build_visual_reference_plan(
    characters: list[dict[str, Any]],
    environments: list[dict[str, Any]],
    shots: list[dict[str, Any]],
    project_id: str,
    props: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build reference-sheet prompts and attach stable reference IDs to shots.

    Optional props are explicit production-design records with prop_id, display_name,
    and optional description/continuity_notes. The function does not guess props
    from screenplay prose.
    """
    if not project_id.strip():
        raise ValueError("project_id must be a non-empty string")

    assets: list[dict[str, Any]] = []
    character_refs: dict[str, str] = {}
    environment_refs: dict[str, str] = {}
    prop_refs: dict[str, str] = {}
    negative = "identity drift, inconsistent proportions, duplicate subject, text, watermark, logo, collage artifacts"

    for character in characters:
        cid = character["character_id"]
        name = character.get("display_name") or cid
        identity = character.get("visual_identity", {})
        details = [identity.get(key, "") for key in ("age_appearance", "build", "face", "hair", "wardrobe_baseline")]
        known = "; ".join(value for value in details if value.strip())
        palette = ", ".join(identity.get("color_palette", []))
        locked = ", ".join(identity.get("locked_attributes", []))
        prompt = (
            f"Create a production-grade fictional character master reference sheet for {name}. "
            "Show the same character consistently in a neutral full-body front view, three-quarter view, "
            "side profile, back view, and a small set of clear facial expressions. Use a plain neutral "
            "studio background, even reference lighting, readable anatomy, and consistent scale. "
            "This is a model-sheet reference, not a cinematic scene. "
            f"Approved character details: {known or 'NOT YET SPECIFIED — leave design decisions for director approval'}. "
            f"Palette: {palette or 'not yet approved'}. Locked traits: {locked or 'none approved yet'}. "
            "Do not invent details that conflict with approved character-bible fields."
        )
        aid = f"ref-character-{_slug(cid)}"
        assets.append(_asset(aid, project_id, "character", cid, prompt, negative,
                             ["reference", "character", "model-sheet"]))
        character_refs[cid] = aid
        identity["reference_asset_ids"] = sorted(set(identity.get("reference_asset_ids", []) + [aid]))

    for environment in environments:
        lid = environment["location_id"]
        name = environment.get("display_name") or lid
        identity = environment.get("environment_identity", {})
        known = "; ".join(value for value in (identity.get("architecture", ""), identity.get("layout", ""), identity.get("lighting_baseline", ""), identity.get("weather_baseline", "")) if value.strip())
        materials = ", ".join(identity.get("materials", []))
        palette = ", ".join(identity.get("color_palette", []))
        prompt = (
            f"Create a production-design environment reference sheet for {name}. Show a coherent, "
            "unoccupied establishing view plus a simple top-down spatial layout and three useful "
            "camera-angle views. Preserve geography, entrances, exits, major set pieces, and scale. "
            "Use consistent architectural design and neutral reference lighting. "
            f"Interior/exterior: {identity.get('interior_exterior', 'unspecified')}. "
            f"Approved design details: {known or 'NOT YET SPECIFIED — do not fabricate; flag for design review'}. "
            f"Materials: {materials or 'not yet approved'}. Palette: {palette or 'not yet approved'}. "
            "This is an environment continuity sheet, not a montage of unrelated locations."
        )
        aid = f"ref-environment-{_slug(lid)}"
        assets.append(_asset(aid, project_id, "environment", lid, prompt, negative,
                             ["reference", "environment", "location-sheet"]))
        environment_refs[lid] = aid
        identity["reference_asset_ids"] = sorted(set(identity.get("reference_asset_ids", []) + [aid]))

    for prop in props or []:
        pid = prop["prop_id"]
        name = prop.get("display_name") or pid
        description = prop.get("description", "").strip()
        notes = "; ".join(prop.get("continuity_notes", []))
        prompt = (
            f"Create a consistent production prop reference sheet for {name}. Show one object "
            "in front, side, back, and three-quarter views, plus a close detail of distinctive "
            f"features. Description: {description or 'not specified; request production-design review'}. "
            f"Continuity notes: {notes or 'none supplied'}. Plain neutral background; no people or text."
        )
        aid = f"ref-prop-{_slug(pid)}"
        assets.append(_asset(aid, project_id, "prop", pid, prompt, negative,
                             ["reference", "prop", "turnaround"]))
        prop_refs[pid] = aid

    for shot in shots:
        generation = shot.setdefault("generation", {})
        continuity = shot.get("continuity", {})
        refs = list(generation.get("reference_asset_ids", []))
        refs.extend(character_refs[cid] for cid in continuity.get("character_ids", []) if cid in character_refs)
        location_id = continuity.get("location_id")
        if location_id in environment_refs:
            refs.append(environment_refs[location_id])
        generation["reference_asset_ids"] = sorted(set(refs))
        generation["reference_guidance"] = (
            "Use the referenced character and environment master sheets as identity and geography anchors. "
            "Do not redesign faces, body proportions, wardrobe, architecture, layout, or key visual traits. "
            "If a required reference is still only planned, flag it for generation before final shot rendering."
        )

    return {
        "schema_version": "1.0.0",
        "project_id": project_id,
        "assets": assets,
        "character_reference_ids": character_refs,
        "environment_reference_ids": environment_refs,
        "prop_reference_ids": prop_refs,
        "generation_status": "planned_only",
        "notes": "Reference prompts and stable IDs only. No image model was called and no image files were created.",
    }
