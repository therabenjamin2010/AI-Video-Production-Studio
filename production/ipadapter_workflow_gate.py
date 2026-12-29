"""Conservative opt-in gate for IPAdapter multi-reference still-image workflows.

This module validates supplied evidence only. It never builds or submits a graph.
"""
from __future__ import annotations

from typing import Any

REQUIRED_NODE_CLASSES = {"IPAdapterUnifiedLoader", "IPAdapterAdvanced"}
REQUIRED_MODEL_FOLDERS = {"checkpoint": "checkpoints", "ipadapter": "ipadapter", "clip_vision": "clip_vision"}


def assess_ipadapter_candidate(workflow: Any, node_info: dict[str, Any],
                               model_inventory: dict[str, Any],
                               compatibility_review: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return blockers for a proposed graph; never equate node presence with compatibility."""
    blockers: list[str] = []
    warnings: list[str] = []
    if not isinstance(workflow, dict) or not workflow:
        blockers.append("A non-empty ComfyUI API workflow graph is required.")
        workflow = {}
    classes = {node.get("class_type") for node in workflow.values() if isinstance(node, dict)}
    for required in sorted(REQUIRED_NODE_CLASSES):
        if required not in classes:
            blockers.append(f"Workflow graph is missing required node class: {required}.")
        if not isinstance(node_info.get(required), dict) or not node_info.get(required):
            blockers.append(f"Installed ComfyUI does not expose {required} through /object_info.")
    advanced = node_info.get("IPAdapterAdvanced", {})
    inputs = advanced.get("input", {}) if isinstance(advanced, dict) else {}
    declared = {}
    for group in ("required", "optional"):
        values = inputs.get(group, {}) if isinstance(inputs, dict) else {}
        if isinstance(values, dict):
            declared.update(values)
    if "image" not in declared:
        blockers.append("Installed IPAdapterAdvanced schema does not expose an image input.")
    else:
        spec = declared["image"]
        kind = spec[0] if isinstance(spec, list) and spec else None
        if kind != "IMAGE":
            blockers.append("IPAdapterAdvanced image input is not declared as IMAGE by this server.")
        else:
            warnings.append("IMAGE input type alone does not prove multi-image batching or embedding-combination semantics.")
    for label, folder in REQUIRED_MODEL_FOLDERS.items():
        listing = model_inventory.get(folder, {}) if isinstance(model_inventory, dict) else {}
        if listing.get("status") != "listed":
            blockers.append(f"ComfyUI {folder} model inventory is unavailable.")
        elif not listing.get("files"):
            blockers.append(f"No candidate {label} file is installed in ComfyUI {folder}.")
    review = compatibility_review if isinstance(compatibility_review, dict) else {}
    for key, description in (
        ("checkpoint_file", "exact checkpoint filename"),
        ("ipadapter_file", "exact IPAdapter weight filename"),
        ("clip_vision_file", "exact CLIP Vision filename"),
    ):
        value = review.get(key)
        folder = REQUIRED_MODEL_FOLDERS[key.removesuffix("_file")]
        files = model_inventory.get(folder, {}).get("files", []) if isinstance(model_inventory, dict) else []
        if not isinstance(value, str) or not value.strip():
            blockers.append(f"Compatibility review must identify the {description}.")
        elif value not in files:
            blockers.append(f"Reviewed {description} is not present in the current ComfyUI inventory.")
    if review.get("checkpoint_adapter_pairing_verified") is not True:
        blockers.append("Checkpoint-to-IPAdapter architecture and weight pairing has not been explicitly verified.")
    if review.get("clip_vision_pairing_verified") is not True:
        blockers.append("CLIP Vision pairing has not been explicitly verified.")
    if review.get("multi_image_batch_semantics_verified") is not True:
        blockers.append("Multi-image batch semantics have not been verified for this exact node/model combination.")
    if review.get("reviewed_by_operator") is not True:
        blockers.append("An operator has not explicitly approved this exact compatibility review.")
    return {
        "status": "blocked" if blockers else "eligible_for_manual_smoke_test",
        "blockers": blockers,
        "warnings": warnings,
        "required_node_classes": sorted(REQUIRED_NODE_CLASSES),
        "workflow_node_classes": sorted(str(value) for value in classes if isinstance(value, str)),
        "selected_model_files": {folder: review.get(folder + "_file") for folder in REQUIRED_MODEL_FOLDERS.values()},
        "generation_started": False,
        "workflow_submitted": False,
        "limitations": [
            "This gate does not create a workflow or infer compatibility from filenames.",
            "Eligibility requires operator-supplied evidence for exact checkpoint, adapter, CLIP Vision and multi-image semantics.",
            "Eligible means only that a bounded manual still-image smoke test may be considered; it is not runtime or visual-quality approval.",
        ],
    }

