"""ComfyUI API-workflow dependency and binding validator.

Validation is read-only: it inspects a local ComfyUI /object_info response and
an operator-supplied API workflow. It never submits a generation prompt.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from production.smoke_tests import _comfy_get, _comfy_server_url

MAX_TEMPLATE_BYTES = 2 * 1024 * 1024
KNOWN_BINDINGS = {
    "prompt", "negative_prompt", "seed", "width", "height", "fps",
    "duration_seconds", "frames", "reference_image_filename",
}


def _lookup_path(document: Any, dotted_path: str) -> tuple[bool, Any]:
    current = document
    for part in dotted_path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            return False, None
    return True, current


def _input_schema(node_info: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    inputs = node_info.get("input", {}) if isinstance(node_info, dict) else {}
    required = inputs.get("required", {}) if isinstance(inputs, dict) else {}
    optional = inputs.get("optional", {}) if isinstance(inputs, dict) else {}
    return (required if isinstance(required, dict) else {},
            optional if isinstance(optional, dict) else {})


def validate_comfyui_workflow(root: str | Path, workflow_template_path: str,
                              server: str = "http://127.0.0.1:8188") -> dict[str, Any]:
    """Compare API workflow node classes, inputs and bindings with local ComfyUI."""
    project = Path(root).resolve()
    server = _comfy_server_url(server)
    supplied = Path(workflow_template_path)
    if supplied.is_absolute():
        raise ValueError("workflow template path must be relative to the studio project.")
    template_file = (project / supplied).resolve()
    if not template_file.is_relative_to(project) or not template_file.is_file():
        raise ValueError("workflow template must be an existing file inside the project.")
    if template_file.stat().st_size > MAX_TEMPLATE_BYTES:
        raise ValueError("workflow template exceeds the 2 MB safety limit.")
    try:
        template = json.loads(template_file.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("workflow template must be valid UTF-8 JSON.") from exc
    workflow = template.get("workflow") if isinstance(template, dict) else None
    bindings = template.get("bindings") if isinstance(template, dict) else None
    if not isinstance(workflow, dict) or not workflow:
        raise ValueError("workflow template must contain a non-empty API-format workflow object.")
    if not isinstance(bindings, dict) or not bindings:
        raise ValueError("workflow template must contain explicit bindings.")

    object_info, _ = _comfy_get(server, "/object_info")
    if not isinstance(object_info, dict):
        raise RuntimeError("ComfyUI /object_info did not return a node metadata object.")

    missing_nodes: list[dict[str, str]] = []
    node_issues: list[dict[str, str]] = []
    unknown_model_choices: list[dict[str, str]] = []
    model_checks: list[dict[str, str]] = []
    for node_id, node in workflow.items():
        if not isinstance(node, dict) or not isinstance(node.get("class_type"), str) or not isinstance(node.get("inputs"), dict):
            node_issues.append({"node_id": str(node_id), "issue": "Malformed API node; expected class_type and inputs."})
            continue
        class_type = node["class_type"]
        metadata = object_info.get(class_type)
        if not isinstance(metadata, dict):
            missing_nodes.append({"node_id": str(node_id), "class_type": class_type})
            continue
        required, optional = _input_schema(metadata)
        inputs = node["inputs"]
        for input_name in required:
            if input_name not in inputs:
                node_issues.append({"node_id": str(node_id), "class_type": class_type,
                                    "issue": f"Missing required input: {input_name}"})
        for input_name, value in inputs.items():
            schema = required.get(input_name, optional.get(input_name))
            if schema is None:
                node_issues.append({"node_id": str(node_id), "class_type": class_type,
                                    "issue": f"Input is not declared by installed node: {input_name}"})
                continue
            choices = schema[0] if isinstance(schema, list) and schema else None
            is_model_selector = any(token in input_name.lower() for token in
                                    ("model", "checkpoint", "ckpt", "vae", "lora", "clip", "unet"))
            if isinstance(value, str) and isinstance(choices, list) and is_model_selector:
                if value in choices:
                    model_checks.append({"node_id": str(node_id), "input": input_name, "value": value,
                                         "status": "listed_by_comfyui"})
                elif choices and all(isinstance(choice, str) for choice in choices):
                    unknown_model_choices.append({"node_id": str(node_id), "input": input_name,
                                                   "value": value, "status": "not_in_installed_choices"})

    # ComfyUI API links are [source_node_id, output_index] pairs. Check
    # that every referenced source exists and, when metadata advertises outputs,
    # that the requested output slot is valid.
    link_issues: list[dict[str, str]] = []
    for target_id, target_node in workflow.items():
        if not isinstance(target_node, dict) or not isinstance(target_node.get("inputs"), dict):
            continue
        for input_name, value in target_node["inputs"].items():
            if not (isinstance(value, list) and len(value) == 2
                    and isinstance(value[0], str) and isinstance(value[1], int)
                    and not isinstance(value[1], bool)):
                continue
            source_id, output_index = value
            source_node = workflow.get(source_id)
            if not isinstance(source_node, dict):
                link_issues.append({"node_id": str(target_id), "input": str(input_name),
                                    "issue": f"Link references missing source node: {source_id}"})
                continue
            source_class = source_node.get("class_type")
            source_metadata = object_info.get(source_class, {}) if isinstance(source_class, str) else {}
            advertised_outputs = source_metadata.get("output") if isinstance(source_metadata, dict) else None
            if isinstance(advertised_outputs, list) and output_index >= len(advertised_outputs):
                link_issues.append({"node_id": str(target_id), "input": str(input_name),
                                    "issue": f"Link requests output {output_index} from {source_id}, "
                                             f"but installed metadata advertises {len(advertised_outputs)} outputs."})

    binding_issues: list[dict[str, str]] = []
    binding_targets: list[dict[str, str]] = []
    for variable, path in bindings.items():
        if variable not in KNOWN_BINDINGS:
            binding_issues.append({"variable": str(variable), "issue": "Unsupported binding variable."})
            continue
        if not isinstance(path, str) or not path.strip():
            binding_issues.append({"variable": str(variable), "issue": "Binding path must be a non-empty string."})
            continue
        parts = path.split(".")
        if len(parts) != 3 or parts[1] != "inputs":
            binding_issues.append({"variable": str(variable), "issue": "Binding must target <node_id>.inputs.<input_name>."})
            continue
        exists, _ = _lookup_path(workflow, path)
        if not exists:
            binding_issues.append({"variable": str(variable), "issue": f"Binding path does not exist: {path}"})
            continue
        node = workflow.get(parts[0], {})
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict) or parts[2] not in node["inputs"]:
            binding_issues.append({"variable": str(variable), "issue": "Binding target is not a workflow node input."})
            continue
        binding_targets.append({"variable": variable, "path": path, "class_type": str(node.get("class_type", ""))})

    required_smoke = {"prompt", "width", "height"}
    if not ({"frames"} <= set(bindings) or {"duration_seconds", "fps"} <= set(bindings)):
        required_smoke.add("frames_or_duration_and_fps")
    missing_smoke = sorted(name for name in required_smoke if name not in bindings and
                           name != "frames_or_duration_and_fps")
    if "frames_or_duration_and_fps" in required_smoke:
        missing_smoke.append("frames_or_duration_and_fps")
    if missing_smoke:
        binding_issues.append({"variable": "video_smoke_test",
                               "issue": "Video smoke-test bindings missing: " + ", ".join(missing_smoke)})

    errors = len(missing_nodes) + len(node_issues) + len(binding_issues) + len(link_issues)
    status = "failed" if errors else ("review" if unknown_model_choices else "passed")
    return {
        "status": status, "server": server, "workflow_template": workflow_template_path,
        "node_count": len(workflow), "installed_node_count": len(workflow) - len(missing_nodes),
        "missing_nodes": missing_nodes, "node_issues": node_issues,
        "binding_targets": binding_targets, "binding_issues": binding_issues, "link_issues": link_issues,
        "model_checks": model_checks, "model_choice_warnings": unknown_model_choices,
        "summary": {"missing_node_count": len(missing_nodes), "node_issue_count": len(node_issues),
                    "binding_issue_count": len(binding_issues), "link_issue_count": len(link_issues),\n                    "model_choice_warning_count": len(unknown_model_choices)},
        "server_node_metadata_verified": True,
        "generation_verified": False,
        "runtime_verified": False,
        "limitations": [
            "Node classes and declared inputs were compared with this ComfyUI server's /object_info metadata.",
            "A listed node does not prove its model loads or its execution succeeds.",
            "Model selector comparisons are heuristic and only inspect literal string inputs with advertised choices.",
            "Custom-node package versions, GPU compatibility, output semantics and visual quality are not verified.",
            "This validation does not submit a generation job or download media.",
        ],
    }
