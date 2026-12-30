"""Read-only runtime preflight for the native Wan2.1 VACE ComfyUI workflow.

This module performs HTTP GET requests only. It never uploads media, queues a prompt,
installs dependencies, downloads models, or starts a render.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from generation.video import validate_vace_video_template

REQUIRED_MODELS = {
    "diffusion_models": "wan2.1_vace_1.3B_fp16.safetensors",
    "text_encoders": "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
    "vae": "wan_2.1_vae.safetensors",
}
REQUIRED_DA3_NODES = ("LoadDA3Model", "DA3Inference", "DA3Render")
REQUIRED_DA3_MODEL = "depth_anything_3_small.safetensors"
REQUIRED_NODES = (
    "LoadVideo", "GetVideoComponents", "UNETLoader", "ModelSamplingSD3",
    "CLIPLoader", "CLIPTextEncode", "VAELoader", "WanVaceToVideo",
    "KSampler", "VAEDecode", "CreateVideo", "SaveVideo",
)


class PreflightError(RuntimeError):
    """Raised when ComfyUI cannot be inspected or the template is invalid."""


def _get_json(server: str, path: str, timeout: float) -> Any:
    request = urllib.request.Request(server.rstrip("/") + path, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise PreflightError(f"GET {path} failed: {exc}") from exc
    try:
        return json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PreflightError(f"GET {path} did not return valid JSON") from exc



def _node_input_compatibility(input_spec: dict[str, Any], template_inputs: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Compare API prompt inputs with regular and selected DynamicCombo inputs."""
    accepted: set[str] = set()
    required: set[str] = set()
    for group in ("required", "optional", "hidden"):
        accepted.update((input_spec.get(group) or {}).keys())
    required.update((input_spec.get("required") or {}).keys())

    # ComfyUI V3 DynamicCombo exposes its selected option's child widgets under
    # dotted API prompt keys (for example output.normalization). The node's
    # object_info schema carries those children inside the selected option.
    for group in ("required", "optional"):
        for input_name, spec in (input_spec.get(group) or {}).items():
            if not isinstance(spec, (list, tuple)) or len(spec) < 2:
                continue
            io_type, config = spec[0], spec[1]
            if io_type != "COMFY_DYNAMICCOMBO_V3" or not isinstance(config, dict):
                continue
            selected = template_inputs.get(input_name)
            options = config.get("options") or []
            selected_option = next(
                (option for option in options
                 if isinstance(option, dict) and option.get("key") == selected),
                None,
            )
            if selected_option is None:
                continue
            child_inputs = selected_option.get("inputs") or {}
            for child_group in ("required", "optional"):
                children = child_inputs.get(child_group) or {}
                for child_name in children:
                    dotted_name = f"{input_name}.{child_name}"
                    accepted.add(dotted_name)
                    if child_group == "required":
                        required.add(dotted_name)

    unknown = sorted(set(template_inputs) - accepted)
    missing = sorted(required - set(template_inputs))
    return unknown, missing

def inspect_vace_runtime(server: str, template: dict[str, Any], timeout: float = 15) -> dict[str, Any]:
    """Inspect a ComfyUI host without changing its state or submitting a job."""
    validate_vace_video_template(template)
    report: dict[str, Any] = {
        "server": server.rstrip("/"),
        "task": "vace-runtime-readiness",
        "read_only": True,
        "checks": {},
        "ready_for_generation": False,
        "limitations": [
            "No media was uploaded and the MP4 upload endpoint was not exercised.",
            "No prompt was queued and no render or GPU inference was started.",
            "Disk space and model loadability cannot be proven by these HTTP endpoints.",
            "GPU free memory is reported as observed; no unsupported minimum-memory guarantee is applied.",
        ],
    }
    stats = _get_json(server, "/system_stats", timeout)
    report["checks"]["system_stats"] = {"ok": isinstance(stats, dict), "details": stats}
    if not isinstance(stats, dict):
        raise PreflightError("ComfyUI /system_stats response is not an object")

    object_info = _get_json(server, "/object_info", timeout)
    if not isinstance(object_info, dict):
        raise PreflightError("ComfyUI /object_info response is not an object")
    workflow = template["workflow"]
    uses_da3 = any(node.get("class_type") in REQUIRED_DA3_NODES
                   for node in workflow.values() if isinstance(node, dict))
    required_nodes = REQUIRED_NODES + (REQUIRED_DA3_NODES if uses_da3 else ())
    missing_nodes = [name for name in required_nodes if name not in object_info]
    node_details = {}
    for node_id, node in workflow.items():
        node_type = node["class_type"]
        definition = object_info.get(node_type)
        if not isinstance(definition, dict):
            continue
        input_spec = definition.get("input", {})
        template_inputs = node.get("inputs", {})
        unknown_inputs, missing_required_inputs = _node_input_compatibility(input_spec, template_inputs)
        node_details[node_type] = {
            "available": True,
            "unknown_template_inputs": unknown_inputs,
            "missing_required_inputs": missing_required_inputs,
        }
    report["checks"]["nodes"] = {
        "ok": not missing_nodes and all(
            not item["unknown_template_inputs"] and not item["missing_required_inputs"]
            for item in node_details.values()
        ),
        "required": list(required_nodes),
        "missing": missing_nodes,
        "details": node_details,
    }

    required_models = dict(REQUIRED_MODELS)
    if uses_da3:
        required_models["geometry_estimation"] = REQUIRED_DA3_MODEL
    model_checks = {}
    for folder, filename in required_models.items():
        try:
            entries = _get_json(server, f"/models/{folder}", timeout)
            if not isinstance(entries, list):
                raise PreflightError(f"/models/{folder} did not return a list")
            available = filename in entries
            model_checks[folder] = {"required": filename, "available": available}
        except PreflightError as exc:
            model_checks[folder] = {"required": filename, "available": False, "error": str(exc)}
    report["checks"]["models"] = {
        "ok": all(item["available"] for item in model_checks.values()),
        "details": model_checks,
    }

    devices = stats.get("devices", [])
    report["checks"]["gpu"] = {
        "ok": bool(devices),
        "devices": [
            {
                key: device.get(key)
                for key in ("name", "type", "index", "vram_total", "vram_free", "torch_vram_total", "torch_vram_free")
                if key in device
            }
            for device in devices if isinstance(device, dict)
        ],
        "note": "Reported device information only; this is not a VACE memory compatibility verdict.",
    }
    report["checks"]["upload"] = {
        "ok": None,
        "endpoint": "POST /upload/image",
        "note": "Not tested: requires a real MP4 upload. This preflight deliberately performs GET requests only.",
    }
    report["ready_for_generation"] = (
        report["checks"]["nodes"]["ok"]
        and report["checks"]["models"]["ok"]
        and report["checks"]["gpu"]["ok"]
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only ComfyUI Wan2.1 VACE runtime preflight.")
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--template", type=Path, default=Path("workflows/wan2.1_vace_1.3b_control_api.json"))
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--output", type=Path, help="Optional JSON report path")
    args = parser.parse_args()
    try:
        template = json.loads(args.template.read_text(encoding="utf-8"))
        report = inspect_vace_runtime(args.server, template, args.timeout)
    except (OSError, json.JSONDecodeError, ValueError, PreflightError) as exc:
        print(f"VACE preflight failed: {exc}", file=sys.stderr)
        return 2
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    print(rendered)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["ready_for_generation"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
