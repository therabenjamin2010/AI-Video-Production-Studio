"""Evidence-based matching of ComfyUI workflow model selectors to local inventory."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from production.comfyui_validator import MAX_TEMPLATE_BYTES, _input_schema
from production.smoke_tests import _comfy_get, _comfy_server_url

INVENTORY_PATH = "build/resource-inventory.json"


def match_workflow_models(root: str | Path, workflow_template_path: str,
                          server: str = "http://127.0.0.1:8188") -> dict[str, Any]:
    """Match literal workflow selectors against installed ComfyUI choices and inventory.

    Exact filename matching only. A match is evidence of availability, not proof
    that the model architecture can load or execute in the selected graph.
    """
    project = Path(root).resolve()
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
    if not isinstance(workflow, dict) or not workflow:
        raise ValueError("workflow template must contain a non-empty API-format workflow.")

    inventory_file = project / INVENTORY_PATH
    if not inventory_file.is_file():
        raise ValueError("No saved model inventory. Run a local resource scan first.")
    try:
        inventory = json.loads(inventory_file.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Saved model inventory is not valid JSON.") from exc
    models = inventory.get("models", []) if isinstance(inventory, dict) else []
    if not isinstance(models, list):
        raise ValueError("Saved model inventory has an invalid models list.")

    server = _comfy_server_url(server)
    object_info, _ = _comfy_get(server, "/object_info")
    if not isinstance(object_info, dict):
        raise RuntimeError("ComfyUI /object_info did not return node metadata.")

    selectors = []
    missing_nodes = []
    for node_id, node in workflow.items():
        if not isinstance(node, dict) or not isinstance(node.get("class_type"), str) or not isinstance(node.get("inputs"), dict):
            continue
        class_type = node["class_type"]
        metadata = object_info.get(class_type)
        if not isinstance(metadata, dict):
            missing_nodes.append({"node_id": str(node_id), "class_type": class_type})
            continue
        required, optional = _input_schema(metadata)
        for input_name, value in node["inputs"].items():
            schema = required.get(input_name, optional.get(input_name))
            is_selector = any(token in input_name.lower() for token in
                              ("model", "checkpoint", "ckpt", "vae", "lora", "clip", "unet"))
            if not is_selector:
                continue
            choices = schema[0] if isinstance(schema, list) and schema else None
            if not isinstance(value, str) or not value.strip():
                continue
            advertised = value in choices if isinstance(choices, list) else None
            exact = [m for m in models if isinstance(m, dict) and
                     (m.get("name") == value or Path(str(m.get("path", ""))).name == value)]
            if advertised is False:
                status = "missing_model"
                reason = "Workflow selector value is not advertised by this ComfyUI node."
            elif exact and advertised is True:
                status = "compatible"
                reason = "Exact filename exists in the saved inventory and is advertised by this node."
            elif advertised is True:
                status = "needs_review"
                reason = "ComfyUI advertises this selector value, but it was not found in the saved inventory."
            elif exact:
                status = "needs_review"
                reason = "Inventory contains the exact filename, but this node does not expose a comparable choice list."
            else:
                status = "unknown"
                reason = "No exact inventory or advertised-choice match could be established."
            selectors.append({
                "node_id": str(node_id), "class_type": class_type, "input": input_name,
                "workflow_value": value, "status": status, "reason": reason,
                "inventory_matches": [{"name": m.get("name"), "path": m.get("path"),
                                       "kind": m.get("kind"), "size_bytes": m.get("size_bytes")}
                                      for m in exact],
                "advertised_choice_count": len(choices) if isinstance(choices, list) else None,
            })

    if missing_nodes:
        overall = "missing_nodes"
    elif any(x["status"] == "missing_model" for x in selectors):
        overall = "missing_model"
    elif not selectors or any(x["status"] in {"unknown", "needs_review"} for x in selectors):
        overall = "needs_review"
    else:
        overall = "compatible"
    return {
        "status": overall, "workflow_template": workflow_template_path, "server": server,
        "model_family": template.get("model_family"), "model_name": template.get("model_name"),
        "selector_count": len(selectors), "selectors": selectors, "missing_nodes": missing_nodes,
        "summary": {
            "compatible": sum(x["status"] == "compatible" for x in selectors),
            "needs_review": sum(x["status"] in {"needs_review", "unknown"} for x in selectors),
            "missing_model": sum(x["status"] == "missing_model" for x in selectors),
            "missing_nodes": len(missing_nodes),
        },
        "runtime_verified": False,
        "limitations": [
            "Matching uses exact filenames and ComfyUI-advertised selector choices; it does not infer architecture from filenames.",
            "A compatible result means selector availability only, not successful model loading, workflow execution, hardware fit or visual quality.",
            "Unlisted selector inputs and non-selector dependencies may require manual review.",
        ],
    }
