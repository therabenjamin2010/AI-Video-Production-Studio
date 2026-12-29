"""Conservative opt-in gate for IPAdapter multi-reference still-image workflows.

This module validates supplied evidence and graph wiring only. It never submits a graph.
"""
from __future__ import annotations

from typing import Any

REQUIRED_NODE_CLASSES = {"IPAdapterUnifiedLoader", "IPAdapterAdvanced"}
REQUIRED_MODEL_FOLDERS = {"checkpoint": "checkpoints", "ipadapter": "ipadapter", "clip_vision": "clip_vision"}


def _node_inputs(node: dict[str, Any]) -> dict[str, Any]:
    value = node.get("inputs", {})
    return value if isinstance(value, dict) else {}


def _link(value: Any, workflow: dict[str, Any], label: str, blockers: list[str]) -> tuple[str, int] | None:
    if not isinstance(value, list) or len(value) < 2:
        blockers.append(f"Workflow input {label} must be connected to another node.")
        return None
    source, output_index = value[0], value[1]
    source_id = str(source)
    if source_id not in workflow or not isinstance(workflow[source_id], dict):
        blockers.append(f"Workflow input {label} points to missing source node {source_id}.")
        return None
    if isinstance(output_index, bool) or not isinstance(output_index, int) or output_index < 0:
        blockers.append(f"Workflow input {label} has an invalid source output index.")
        return None
    return source_id, output_index


def _declared_output(node_info: dict[str, Any], index: int) -> str | None:
    outputs = node_info.get("output", [])
    if isinstance(outputs, list) and 0 <= index < len(outputs):
        value = outputs[index]
        return value if isinstance(value, str) else None
    return None


def assess_ipadapter_candidate(workflow: Any, node_info: dict[str, Any],
                               model_inventory: dict[str, Any],
                               compatibility_review: dict[str, Any] | None = None) -> dict[str, Any]:
    """Check graph wiring, live node schemas, installed files and operator review."""
    blockers: list[str] = []
    warnings: list[str] = []
    if not isinstance(workflow, dict) or not workflow:
        blockers.append("A non-empty ComfyUI API workflow graph is required.")
        workflow = {}

    nodes = {str(key): value for key, value in workflow.items() if isinstance(value, dict)}
    classes = {node.get("class_type") for node in nodes.values()}
    for required in sorted(REQUIRED_NODE_CLASSES):
        if required not in classes:
            blockers.append(f"Workflow graph is missing required node class: {required}.")
        if not isinstance(node_info.get(required), dict) or not node_info.get(required):
            blockers.append(f"Installed ComfyUI does not expose {required} through /object_info.")

    loader_ids = [key for key, node in nodes.items() if node.get("class_type") == "IPAdapterUnifiedLoader"]
    apply_ids = [key for key, node in nodes.items() if node.get("class_type") == "IPAdapterAdvanced"]
    if len(loader_ids) != 1:
        blockers.append("Workflow must contain exactly one IPAdapterUnifiedLoader node.")
    if len(apply_ids) != 1:
        blockers.append("Workflow must contain exactly one IPAdapterAdvanced node.")

    if len(apply_ids) == 1:
        apply = nodes[apply_ids[0]]
        apply_inputs = _node_inputs(apply)
        for name in ("model", "ipadapter", "image"):
            if name not in apply_inputs:
                blockers.append(f"IPAdapterAdvanced graph node is missing its {name} input.")
        links = {name: _link(apply_inputs.get(name), nodes, f"IPAdapterAdvanced.{name}", blockers)
                 for name in ("model", "ipadapter", "image")}
        model_link, adapter_link, image_link = links["model"], links["ipadapter"], links["image"]
        if model_link and adapter_link:
            if model_link[0] != adapter_link[0]:
                blockers.append("IPAdapterAdvanced model and ipadapter inputs must come from the same loader node.")
            elif nodes[model_link[0]].get("class_type") != "IPAdapterUnifiedLoader":
                blockers.append("IPAdapterAdvanced model and ipadapter inputs must originate from IPAdapterUnifiedLoader.")
            else:
                model_type = _declared_output(node_info.get("IPAdapterUnifiedLoader", {}), model_link[1])
                adapter_type = _declared_output(node_info.get("IPAdapterUnifiedLoader", {}), adapter_link[1])
                if model_type and model_type != "MODEL":
                    blockers.append("Unified loader model connection does not use a MODEL output.")
                if adapter_type and adapter_type != "IPADAPTER":
                    blockers.append("Unified loader adapter connection does not use an IPADAPTER output.")
                if model_link[1] == adapter_link[1]:
                    blockers.append("Unified loader model and IPAdapter connections must use distinct outputs.")
                if not model_type or not adapter_type:
                    blockers.append("Live UnifiedLoader output schema is incomplete; output indices cannot be verified.")
        if image_link:
            image_source = nodes[image_link[0]]
            source_class = image_source.get("class_type")
            source_schema = node_info.get(source_class, {})
            image_type = _declared_output(source_schema, image_link[1]) if isinstance(source_class, str) else None
            if image_type and image_type != "IMAGE":
                blockers.append("IPAdapterAdvanced image connection does not originate from an IMAGE output.")
            if not image_type:
                blockers.append("Live source-node output schema is missing; image connection type cannot be verified.")
            if source_class != "ImageBatch":
                blockers.append("IPAdapterAdvanced.image must be fed by an explicit ImageBatch node, not a single reference image.")
            else:
                batch_schema = node_info.get("ImageBatch", {})
                batch_inputs = batch_schema.get("input", {}) if isinstance(batch_schema, dict) else {}
                batch_required = batch_inputs.get("required", {}) if isinstance(batch_inputs, dict) else {}
                if not isinstance(batch_required, dict) or not {"image1", "image2"}.issubset(batch_required):
                    blockers.append("Installed ImageBatch schema must expose both image1 and image2 inputs.")
                if _declared_output(batch_schema, image_link[1]) != "IMAGE":
                    blockers.append("ImageBatch output connection is not verified as IMAGE.")
                def reference_loaders(node_id: str, seen: set[str] | None = None) -> set[str]:
                    visited = seen if seen is not None else set()
                    if node_id in visited or node_id not in nodes:
                        return set()
                    visited.add(node_id)
                    current = nodes[node_id]
                    current_class = current.get("class_type")
                    if current_class == "LoadImage":
                        return {node_id}
                    if current_class != "ImageBatch":
                        return set()
                    found: set[str] = set()
                    for input_name in ("image1", "image2"):
                        upstream = _link(_node_inputs(current).get(input_name), nodes,
                                         f"ImageBatch.{input_name}", blockers)
                        if upstream:
                            upstream_class = nodes[upstream[0]].get("class_type")
                            upstream_type = _declared_output(node_info.get(upstream_class, {}), upstream[1])
                            if upstream_type != "IMAGE":
                                blockers.append(f"ImageBatch.{input_name} must connect to a declared IMAGE output.")
                            found.update(reference_loaders(upstream[0], visited))
                    return found
                sources = reference_loaders(image_link[0])
                if len(sources) < 2:
                    blockers.append("Multi-reference workflow must combine at least two distinct LoadImage nodes through ImageBatch.")
                source_images = [_node_inputs(nodes[source_id]).get("image") for source_id in sources]
                if any(not isinstance(value, str) or not value.strip() for value in source_images):
                    blockers.append("Every reference LoadImage node must select a non-empty image filename.")
                elif len(set(source_images)) < 2:
                    blockers.append("Multi-reference workflow must select at least two different reference image filenames.")
        # Ensure the adapted model is actually used downstream; otherwise the adapter node is an orphan.
        if model_link:
            consumers = []
            apply_schema = node_info.get("IPAdapterAdvanced", {})
            apply_outputs = apply_schema.get("output", []) if isinstance(apply_schema, dict) else []
            if not isinstance(apply_outputs, list) or not apply_outputs or apply_outputs[0] != "MODEL":
                blockers.append("IPAdapterAdvanced output slot 0 is not declared as MODEL by the installed schema.")
            for consumer_id, consumer in nodes.items():
                if consumer_id == apply_ids[0]:
                    continue
                for input_name, value in _node_inputs(consumer).items():
                    if (input_name == "model" and isinstance(value, list) and len(value) >= 2
                            and str(value[0]) == apply_ids[0]):
                        if value[1] != 0:
                            blockers.append("Downstream model consumer must use IPAdapterAdvanced output slot 0.")
                            continue
                        consumer_class = consumer.get("class_type")
                        consumer_schema = node_info.get(consumer_class, {})
                        consumer_inputs = consumer_schema.get("input", {}) if isinstance(consumer_schema, dict) else {}
                        declared_model = any(
                            isinstance(consumer_inputs.get(group), dict) and "model" in consumer_inputs[group]
                            for group in ("required", "optional")
                        )
                        if not declared_model:
                            blockers.append(f"Downstream node {consumer_id} does not declare a model input in the live schema.")
                        else:
                            consumers.append((consumer_id, consumer_class))
            if not consumers:
                blockers.append("IPAdapterAdvanced model output is not connected to a schema-verified downstream model input.")

    loader_schema = node_info.get("IPAdapterUnifiedLoader", {})
    loader_inputs = loader_schema.get("input", {}) if isinstance(loader_schema, dict) else {}
    preset_spec = loader_inputs.get("required", {}).get("preset") if isinstance(loader_inputs.get("required", {}), dict) else None
    if len(loader_ids) == 1:
        loader_node = nodes[loader_ids[0]]
        loader_values = _node_inputs(loader_node)
        preset_value = loader_values.get("preset")
        choices = preset_spec[0] if isinstance(preset_spec, list) and preset_spec and isinstance(preset_spec[0], list) else None
        if preset_value is None:
            blockers.append("IPAdapterUnifiedLoader must explicitly select a preset.")
        elif choices is not None and preset_value not in choices:
            blockers.append("Selected IPAdapter preset is not offered by the installed node schema.")
        model_link = _link(loader_values.get("model"), nodes, "IPAdapterUnifiedLoader.model", blockers)
        if model_link:
            source = nodes[model_link[0]]
            if source.get("class_type") != "CheckpointLoaderSimple":
                blockers.append("IPAdapterUnifiedLoader.model must originate from CheckpointLoaderSimple.")
            source_type = _declared_output(node_info.get(source.get("class_type"), {}), model_link[1])
            if source_type != "MODEL":
                blockers.append("Checkpoint loader connection does not use a declared MODEL output.")
            checkpoint_name = _node_inputs(source).get("ckpt_name")
            reviewed_checkpoint = (compatibility_review or {}).get("checkpoint_file") if isinstance(compatibility_review, dict) else None
            if not isinstance(checkpoint_name, str) or checkpoint_name != reviewed_checkpoint:
                blockers.append("Workflow checkpoint selector must exactly match the operator-reviewed checkpoint filename.")

    advanced = node_info.get("IPAdapterAdvanced", {})
    inputs = advanced.get("input", {}) if isinstance(advanced, dict) else {}
    declared = {}
    for group in ("required", "optional"):
        values = inputs.get(group, {}) if isinstance(inputs, dict) else {}
        if isinstance(values, dict):
            declared.update(values)
    for name in ("model", "ipadapter", "image"):
        if name not in declared:
            blockers.append(f"Installed IPAdapterAdvanced schema does not expose {name}.")
    if "image" in declared:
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

    for key, description in (
        ("checkpoint_adapter_pairing_verified", "Checkpoint-to-IPAdapter architecture and weight pairing"),
        ("clip_vision_pairing_verified", "CLIP Vision pairing"),
        ("multi_image_batch_semantics_verified", "Multi-image batch semantics for this exact node/model combination"),
        ("reviewed_by_operator", "Operator approval of this exact compatibility review"),
    ):
        if review.get(key) is not True:
            blockers.append(f"{description} has not been explicitly verified.")
    if len(loader_ids) == 1 and review.get("loader_preset") != _node_inputs(nodes[loader_ids[0]]).get("preset"):
        blockers.append("Operator-reviewed loader_preset does not match the workflow's selected preset.")

    return {
        "status": "blocked" if blockers else "eligible_for_manual_smoke_test",
        "blockers": blockers,
        "warnings": warnings,
        "required_node_classes": sorted(REQUIRED_NODE_CLASSES),
        "workflow_node_classes": sorted(str(value) for value in classes if isinstance(value, str)),
        "selected_model_files": {
            folder: review.get(next(key for key, value in REQUIRED_MODEL_FOLDERS.items() if value == folder) + "_file")
            for folder in REQUIRED_MODEL_FOLDERS.values()
        },
        "generation_started": False,
        "workflow_submitted": False,
        "limitations": [
            "This gate validates graph structure and supplied evidence; it does not prove visual quality.",
            "Eligibility requires operator-supplied evidence for exact checkpoint, adapter, CLIP Vision and multi-image semantics.",
            "Eligible means only that a bounded manual still-image smoke test may be considered.",
        ],
    }
