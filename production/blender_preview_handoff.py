"""Conservative handoff audit for Blender animation previews.

The current generation adapters accept still-image references, not MP4 video
references. This module validates preview artifacts for review and records
their provenance without passing them into the video-generation workflow.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


_PREVIEW_FIELDS = (
    ("camera_animation_preview", "camera"),
    ("character_animation_preview", "character"),
)
_MAX_PREVIEW_BYTES = 512 * 1024 * 1024


def _inside(root: Path, value: Any, label: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty project-relative path")
    candidate = Path(value)
    if candidate.is_absolute():
        raise ValueError(f"{label} must be project-relative")
    resolved = (root / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"{label} escapes the project directory")
    return resolved


def _validate_mp4(root: Path, value: Any, label: str) -> tuple[Path, int]:
    path = _inside(root, value, label)
    if path.suffix.lower() != ".mp4" or not path.is_file():
        raise ValueError(f"{label} must point to an existing MP4 file")
    size = path.stat().st_size
    if size <= 12 or size > _MAX_PREVIEW_BYTES:
        raise ValueError(f"{label} is empty or exceeds the 512 MiB preview limit")
    with path.open("rb") as stream:
        header = stream.read(12)
    if len(header) < 12 or header[4:8] != b"ftyp":
        raise ValueError(f"{label} does not have a valid MP4 ftyp signature")
    return path, size


def build_blender_preview_handoff(
    root: str | Path,
    manifest_path: Any,
    shots_document: Any,
    workflow_template: dict[str, Any],
) -> dict[str, Any]:
    """Validate Blender MP4 previews and mark them review-only for current I2V adapters."""
    project = Path(root).resolve()
    if not isinstance(manifest_path, str) or not manifest_path.strip():
        raise ValueError("blender_preview_manifest_path is required when Blender preview handoff is enabled")
    report_path = _inside(project, manifest_path, "blender_preview_manifest_path")
    if not report_path.is_file() or report_path.stat().st_size > 5 * 1024 * 1024:
        raise ValueError("Blender render manifest must exist inside the project and be at most 5 MiB")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if not isinstance(report, dict) or report.get("render_type") != "3d_reference_stills":
        raise ValueError("Blender preview manifest is not a supported 3D reference render report")
    shots = shots_document.get("shots") if isinstance(shots_document, dict) else shots_document
    if not isinstance(shots, list) or not shots:
        raise ValueError("storyboard shots are required for Blender preview matching")
    project_ids = {shot.get("project_id") for shot in shots if isinstance(shot, dict)}
    if len(project_ids) != 1 or report.get("project_id") not in project_ids:
        raise ValueError("Blender preview manifest project_id does not match the storyboard")
    results = report.get("results")
    if not isinstance(results, list):
        raise ValueError("Blender preview manifest results must be a list")
    result_by_shot = {}
    for item in results:
        if not isinstance(item, dict) or not isinstance(item.get("shot_id"), str):
            raise ValueError("Blender preview manifest contains an invalid shot result")
        if item["shot_id"] in result_by_shot:
            raise ValueError(f"duplicate Blender preview result for shot {item['shot_id']}")
        result_by_shot[item["shot_id"]] = item

    # Current adapter contract is intentionally narrow: only a single still
    # image binding is supported. A video binding would be rejected by the
    # existing workflow binder and must never be inferred from arbitrary nodes.
    bindings = workflow_template.get("bindings", {}) if isinstance(workflow_template, dict) else {}
    image_binding_present = isinstance(bindings, dict) and "reference_image_filename" in bindings
    by_shot = {}
    preview_count = 0
    for shot in shots:
        shot_id = shot["shot_id"]
        result = result_by_shot.get(shot_id, {})
        previews = []
        for field, kind in _PREVIEW_FIELDS:
            record = result.get(field) or {}
            if not isinstance(record, dict):
                raise ValueError(f"{field} for {shot_id} must be an object")
            status = record.get("status", "not_requested")
            if status != "rendered":
                if status not in {"not_requested", "not_available", "not_supported", "failed"}:
                    raise ValueError(f"unsupported {field} status for {shot_id}: {status}")
                continue
            path, size = _validate_mp4(project, record.get("output"), f"{field} output for {shot_id}")
            previews.append({
                "kind": kind,
                "status": "validated_review_asset",
                "path": path.relative_to(project).as_posix(),
                "size_bytes": size,
                "reference_compatible": False,
            })
            preview_count += 1
        by_shot[shot_id] = {
            "status": "review_only_unsupported_video_reference" if previews else "no_rendered_previews",
            "previews": previews,
            "generation_input": "existing_reference_image",
            "workflow_reference_binding": "reference_image_filename" if image_binding_present else None,
            "reason": (
                "The selected ComfyUI/SVD XT generation contract accepts a still-image reference; "
                "MP4 camera/character previews are validated for review only and are not sent to the generator."
                if previews else "No completed Blender MP4 preview exists for this shot."
            ),
        }
    return {
        "status": "review_only_unsupported_video_reference" if preview_count else "no_rendered_previews",
        "preview_count": preview_count,
        "compatible_reference_count": 0,
        "by_shot": by_shot,
        "message": (
            f"Validated {preview_count} Blender MP4 preview(s) for review. "
            "The existing image-conditioned video workflow cannot accept MP4 references; "
            "the approved still keyframe remains the only generation input."
            if preview_count else "No completed Blender MP4 previews were found; existing still-image handoff is unchanged."
        ),
    }
