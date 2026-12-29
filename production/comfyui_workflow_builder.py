"""Build model-family-labelled ComfyUI video templates from real API workflows.

This tool never fabricates ComfyUI node graphs. It wraps an operator-exported
API workflow with explicit Studio bindings and editable smoke-test presets.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

MAX_WORKFLOW_BYTES = 2 * 1024 * 1024
FAMILIES = {
    "wan": {"label": "Wan", "width": 832, "height": 480, "fps": 16, "duration_seconds": 2,
            "note": "Starting smoke-test values only; confirm the exact Wan variant and workflow requirements."},
    "ltx_video": {"label": "LTX-Video", "width": 768, "height": 512, "fps": 24, "duration_seconds": 2,
                  "note": "Starting smoke-test values only; confirm the exact LTX model and workflow requirements."},
    "hunyuanvideo": {"label": "HunyuanVideo", "width": 640, "height": 360, "fps": 24, "duration_seconds": 2,
                     "note": "Generic HunyuanVideo label only; it does not select a HunyuanVideo 1.5 checkpoint."},
    "hunyuanvideo15_i2v_step_distilled": {
        "label": "HunyuanVideo 1.5 480p I2V Step-Distilled",
        "width": 848, "height": 480, "fps": 24, "duration_seconds": 1.333,
        "note": "480p image-to-video step-distilled profile; 8 steps balanced, 12 steps maximum, CFG 1, flow shift 7, maximum 33 frames.",
    },
    "generic": {"label": "Generic ComfyUI video", "width": 512, "height": 512, "fps": 8, "duration_seconds": 1,
                "note": "Generic test values; adapt to the selected workflow."},
}
VARIABLE_HINTS = {
    "prompt": ("prompt", "text", "positive"),
    "negative_prompt": ("negative", "negative_prompt"),
    "seed": ("seed",),
    "width": ("width",),
    "height": ("height",),
    "fps": ("fps", "frame_rate"),
    "duration_seconds": ("duration", "seconds"),
    "frames": ("frames", "frame_count", "length"),
    "reference_image_filename": ("image", "reference", "init_image"),
    "steps": ("steps", "step_count", "num_steps"),
    "cfg": ("cfg", "guidance"),
    "flow_shift": ("shift", "flow_shift"),
}


def _safe_file(root: Path, value: str, must_exist: bool = True) -> Path:
    candidate = Path(value)
    if candidate.is_absolute() or not value.strip():
        raise ValueError("workflow paths must be non-empty and project-relative")
    resolved = (root.resolve() / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError("workflow path escapes the studio project")
    if must_exist and not resolved.is_file():
        raise ValueError("workflow file does not exist inside the studio project")
    return resolved


def inspect_api_workflow(root: str | Path, workflow_path: str) -> dict[str, Any]:
    """Read an API-format workflow and expose editable node-input candidates."""
    project = Path(root).resolve()
    path = _safe_file(project, workflow_path)
    if path.stat().st_size > MAX_WORKFLOW_BYTES:
        raise ValueError("API workflow exceeds the 2 MB limit")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("API workflow must be valid UTF-8 JSON") from exc
    workflow = document.get("workflow") if isinstance(document, dict) and "workflow" in document else document
    if not isinstance(workflow, dict) or not workflow:
        raise ValueError("file must contain a non-empty ComfyUI API-format node object")
    nodes = []
    for node_id, node in workflow.items():
        if not isinstance(node, dict) or not isinstance(node.get("class_type"), str) or not isinstance(node.get("inputs"), dict):
            continue
        inputs = []
        for input_name, value in node["inputs"].items():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
                continue
            inputs.append({"name": str(input_name), "value": value,
                           "value_type": type(value).__name__})
        nodes.append({"node_id": str(node_id), "class_type": node["class_type"], "inputs": inputs})
    if not nodes:
        raise ValueError("no valid API-format nodes found; export the workflow using ComfyUI's API format")
    candidates = []
    for variable, hints in VARIABLE_HINTS.items():
        for node in nodes:
            for item in node["inputs"]:
                name = item["name"].lower()
                if any(hint in name for hint in hints):
                    candidates.append({"variable": variable,
                                       "path": f'{node["node_id"]}.inputs.{item["name"]}',
                                       "node_id": node["node_id"], "class_type": node["class_type"],
                                       "input_name": item["name"], "current_value": item["value"]})
    return {"workflow_path": workflow_path, "node_count": len(nodes), "nodes": nodes,
            "binding_candidates": candidates,
            "message": "Workflow inspected. Choose the correct input for each binding; heuristic suggestions require human confirmation."}


def build_model_workflow_template(root: str | Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Wrap an exported workflow with Studio bindings and a model-family profile."""
    project = Path(root).resolve()
    family = str(payload.get("model_family", "generic"))
    if family not in FAMILIES:
        raise ValueError("unsupported model family; choose wan, ltx_video, hunyuanvideo, hunyuanvideo15_i2v_step_distilled or generic")
    source_rel = str(payload.get("source_workflow_path", "")).strip()
    output_rel = str(payload.get("output_template_path", "")).strip()
    source = _safe_file(project, source_rel)
    output = _safe_file(project, output_rel, must_exist=False)
    if source == output:
        raise ValueError("output template must not overwrite the source API workflow")
    if output.exists() and not payload.get("replace_existing", False):
        raise ValueError("output template already exists; choose a new path or explicitly enable replacement")
    if source.stat().st_size > MAX_WORKFLOW_BYTES:
        raise ValueError("API workflow exceeds the 2 MB limit")
    try:
        document = json.loads(source.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("source API workflow must be valid UTF-8 JSON") from exc
    workflow = document.get("workflow") if isinstance(document, dict) and "workflow" in document else document
    if not isinstance(workflow, dict) or not workflow:
        raise ValueError("source must contain a non-empty API-format workflow")
    bindings = payload.get("bindings")
    if not isinstance(bindings, dict):
        raise ValueError("bindings must be an object mapping Studio variables to node input paths")
    allowed = set(VARIABLE_HINTS)
    normalized = {}
    for variable, path in bindings.items():
        if variable not in allowed:
            raise ValueError(f"unsupported Studio binding: {variable}")
        if not isinstance(path, str) or not re.fullmatch(r"[A-Za-z0-9_-]+\.inputs\.[A-Za-z0-9_-]+", path):
            raise ValueError(f"invalid binding path for {variable}")
        node_id, _, input_name = path.partition(".inputs.")
        node = workflow.get(node_id)
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict) or input_name not in node["inputs"]:
            raise ValueError(f"binding target does not exist in source workflow: {path}")
        normalized[variable] = path
    required = {"prompt", "width", "height"}
    if not required.issubset(normalized):
        raise ValueError("prompt, width and height bindings are required")
    if "frames" not in normalized and not {"duration_seconds", "fps"}.issubset(normalized):
        raise ValueError("bind frames, or bind both duration_seconds and fps")
    if family == "hunyuanvideo15_i2v_step_distilled":
        required_hunyuan = {"reference_image_filename", "steps", "cfg", "flow_shift", "frames"}
        if not required_hunyuan.issubset(normalized):
            raise ValueError("HunyuanVideo 1.5 step-distilled I2V requires reference image, frame count, steps, CFG and flow-shift bindings")
        expected_model = "hunyuanvideo1.5_480p_i2v_step_distilled_fp8_scaled.safetensors"
        if str(payload.get("model_name", "")).strip() != expected_model:
            raise ValueError("HunyuanVideo 1.5 step-distilled profile requires the exact 480p FP8 checkpoint name")
        if expected_model not in json.dumps(workflow, ensure_ascii=False):
            raise ValueError("source API workflow does not reference the required 480p step-distilled checkpoint")
        image_binding = normalized["reference_image_filename"]
        image_node_id, _, image_input = image_binding.partition(".inputs.")
        image_node = workflow.get(image_node_id, {})
        if image_node.get("class_type") != "LoadImage" or image_input != "image":
            raise ValueError("HunyuanVideo reference image must bind to a LoadImage.image input")
        i2v_nodes = [(node_id, node) for node_id, node in workflow.items()
                     if isinstance(node, dict) and node.get("class_type") == "HunyuanVideo15ImageToVideo"]
        if len(i2v_nodes) != 1:
            raise ValueError("source API workflow must contain exactly one HunyuanVideo15ImageToVideo node")
        i2v_node_id, i2v_node = i2v_nodes[0]
        i2v_inputs = i2v_node.get("inputs", {})
        start_image = i2v_inputs.get("start_image")
        if not (isinstance(start_image, list) and len(start_image) == 2
                and str(start_image[0]) == image_node_id and start_image[1] == 0):
            raise ValueError("LoadImage output must connect directly to HunyuanVideo15ImageToVideo.start_image")
        for input_name in ("positive", "negative", "vae"):
            connection = i2v_inputs.get(input_name)
            if not (isinstance(connection, list) and len(connection) == 2
                    and str(connection[0]) in workflow
                    and isinstance(workflow[str(connection[0])], dict)):
                raise ValueError(f"HunyuanVideo15ImageToVideo.{input_name} must be connected to an existing workflow node")
        for variable, input_name in (("width", "width"), ("height", "height"), ("frames", "length")):
            if normalized[variable] != f"{i2v_node_id}.inputs.{input_name}":
                raise ValueError(f"HunyuanVideo {variable} binding must target HunyuanVideo15ImageToVideo.inputs.{input_name}")
    profile = dict(FAMILIES[family])
    fps = int(payload.get("fps", profile["fps"]))
    duration = float(payload.get("duration_seconds", profile["duration_seconds"]))
    width = int(payload.get("width", profile["width"]))
    height = int(payload.get("height", profile["height"]))
    if not (1 <= fps <= 120 and 0.25 <= duration <= 30 and 64 <= width <= 4096 and 64 <= height <= 4096):
        raise ValueError("profile values outside safe limits (fps 1-120, duration 0.25-30s, dimensions 64-4096)")
    if "frames" in normalized and payload.get("frames") is not None:
        frames = int(payload["frames"])
        if not 1 <= frames <= 3600:
            raise ValueError("frames must be between 1 and 3600")
    else:
        frames = max(1, round(duration * fps) + 1)
    quality_profiles = None
    reference_conditioning = None
    task = "text-to-video"
    if family == "hunyuanvideo15_i2v_step_distilled":
        task = "image-to-video"
        reference_conditioning = {"workflow_input": {
            "node_class": "HunyuanVideo15ImageToVideo", "input": "start_image", "output_index": 0,
        }}
        quality_profiles = {
            "balanced": {"width": 848, "height": 480, "fps": 24, "steps": 8,
                         "cfg": 1, "flow_shift": 7, "max_frames": 33},
            "maximum": {"width": 848, "height": 480, "fps": 24, "steps": 12,
                        "cfg": 1, "flow_shift": 7, "max_frames": 33},
        }
    template = {
        "template_version": "1.0.0",
        "model_family": family,
        "task": task,
        "quality_profiles": quality_profiles,
        "reference_conditioning": reference_conditioning,
        "frame_count_constraint": {"multiple": 4, "offset": 1} if family == "hunyuanvideo15_i2v_step_distilled" else None,
        "model_name": str(payload.get("model_name", "")).strip() or None,
        "source_workflow_path": source_rel,
        "profile": {"width": width, "height": height, "fps": fps,
                    "duration_seconds": duration, "frames": frames,
                    "note": profile["note"]},
        "workflow": workflow,
        "bindings": normalized,
        "builder_notes": [
            "The API node graph is copied from the supplied ComfyUI export; no nodes are invented.",
            "Model-family label is organizational metadata, not proof of model compatibility.",
            "Confirm each binding points to the intended semantic input and that your workflow consumes the selected model.",
            "Run the dependency validator and a short local video smoke test before production use.",
        ],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(template, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"status": "created", "template_path": output_rel, "model_family": family,
            "model_name": template["model_name"], "node_count": len(workflow),
            "bindings": normalized, "profile": template["profile"],
            "message": "Model-family workflow template created from your exported API graph. Validate it before inference."}
