"""Explicit, bounded local inference smoke tests for discovered Piper voices.

Only a model present in the latest local inventory can be selected. No downloads,
package installs, shell commands, or network requests are performed.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

INVENTORY_FILE = "build/resource-inventory.json"
OUTPUT_DIR = "build/smoke-tests"
MAX_TEXT_LENGTH = 500
TIMEOUT_SECONDS = 120


def run_piper_smoke_test(root: str | Path, model_path: str, text: str) -> dict[str, Any]:
    project = Path(root).resolve()
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_LENGTH:
        raise ValueError(f"test text must contain 1-{MAX_TEXT_LENGTH} characters")
    inventory_path = project / INVENTORY_FILE
    if not inventory_path.is_file():
        raise ValueError("Run a local resource scan before testing a model.")
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    matches = [item for item in inventory.get("models", []) if item.get("path") == model_path]
    if len(matches) != 1:
        raise ValueError("Selected model is not present exactly once in the latest inventory.")
    model = matches[0]
    if model.get("format") != ".onnx" or model.get("kind") != "piper_voice":
        raise ValueError("This smoke-test runner currently supports discovered Piper ONNX voices only.")
    supplied = Path(model_path)
    voice = supplied.resolve() if supplied.is_absolute() else (project / supplied).resolve()
    if not voice.is_file() or voice.suffix.lower() != ".onnx":
        raise ValueError("Selected voice model is unavailable.")
    try:
        voice.relative_to(project)
        output_relative = True
    except ValueError:
        # Absolute external paths are accepted only when explicitly present in inventory.
        output_relative = False
    companion = Path(str(voice) + ".json")
    if not companion.is_file():
        raise ValueError("Matching Piper voice config is missing; expected <model>.onnx.json.")
    executable = shutil.which("piper")
    if not executable:
        raise RuntimeError("Piper executable was not found on PATH. No model was run.")
    digest = hashlib.sha256(str(voice).encode("utf-8")).hexdigest()[:12]
    output_dir = project / OUTPUT_DIR
    output_dir.mkdir(parents=True, exist_ok=True)
    output = output_dir / f"piper-{digest}.wav"
    if not output.resolve().is_relative_to(project):
        raise ValueError("Smoke-test output path escapes the project directory.")
    output.unlink(missing_ok=True)
    command = [executable, "--model", str(voice), "--output_file", str(output)]
    started = datetime.now(timezone.utc)
    try:
        proc = subprocess.run(command, input=text.strip() + "\n", capture_output=True,
                              text=True, timeout=TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired as exc:
        output.unlink(missing_ok=True)
        raise RuntimeError(f"Piper smoke test timed out after {TIMEOUT_SECONDS} seconds.") from exc
    if proc.returncode != 0:
        output.unlink(missing_ok=True)
        detail = (proc.stderr or proc.stdout or "Piper exited unsuccessfully").strip()[-1200:]
        raise RuntimeError(f"Piper smoke test failed: {detail}")
    if not output.is_file() or output.stat().st_size < 44:
        raise RuntimeError("Piper returned success but did not create a valid-sized WAV output.")
    try:
        with wave.open(str(output), "rb") as wav:
            frames, rate = wav.getnframes(), wav.getframerate()
            channels = wav.getnchannels()
            duration = frames / rate if rate else 0
            if frames <= 0 or rate <= 0:
                raise ValueError("WAV contains no audio frames.")
    except (wave.Error, OSError) as exc:
        output.unlink(missing_ok=True)
        raise RuntimeError(f"Piper output is not a readable WAV file: {exc}") from exc
    report = {
        "status": "smoke_test_passed",
        "engine": "piper",
        "model_path": model_path,
        "output_path": str(output.relative_to(project)),
        "output_size_bytes": output.stat().st_size,
        "duration_seconds": round(duration, 3),
        "sample_rate_hz": rate,
        "channels": channels,
        "started_at": started.isoformat(),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "runtime_verified": True,
        "limitations": [
            "This confirms only that this Piper invocation produced readable audio.",
            "It does not assess pronunciation, intelligibility, emotional delivery, voice identity or production mix quality.",
            "The voice should be listened to and approved before assigning it to a character.",
        ],
    }
    report_path = project / OUTPUT_DIR / f"piper-{digest}.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


COMFYUI_TIMEOUT_SECONDS = 20
MAX_IMAGE_BYTES = 30 * 1024 * 1024
MAX_VIDEO_BYTES = 250 * 1024 * 1024


def _comfy_server_url(value: str) -> str:
    from urllib.parse import urlsplit
    import ipaddress

    parsed = urlsplit(value.strip())
    if parsed.scheme != "http" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("ComfyUI server must be a plain HTTP localhost URL.")
    host = parsed.hostname.lower()
    if host != "localhost":
        try:
            if not ipaddress.ip_address(host).is_loopback:
                raise ValueError("For safety, ComfyUI smoke tests can connect only to localhost/loopback.")
        except ValueError as exc:
            if "For safety" in str(exc):
                raise
            raise ValueError("For safety, ComfyUI smoke tests can connect only to localhost/loopback.") from exc
    return value.rstrip("/")


def _comfy_get(server: str, path: str, timeout: int = COMFYUI_TIMEOUT_SECONDS) -> tuple[Any, str]:
    from urllib.request import Request, urlopen
    from urllib.error import URLError

    url = server + path
    try:
        with urlopen(Request(url), timeout=timeout) as response:
            raw = response.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                raise RuntimeError("ComfyUI response exceeded the 8 MB safety limit.")
            content_type = response.headers.get("Content-Type", "")
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Cannot reach ComfyUI at {server}: {exc}") from exc
    try:
        return json.loads(raw.decode("utf-8")), content_type
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"ComfyUI returned invalid JSON for {path}.") from exc


def _optional_comfy_node_info(server: str, node_name: str) -> dict[str, Any]:
    """Return one node's /object_info entry, or an empty object if it is not installed."""
    try:
        payload, _ = _comfy_get(server, "/object_info/" + node_name)
    except RuntimeError:
        return {}
    if not isinstance(payload, dict):
        return {}
    node = payload.get(node_name, {})
    return node if isinstance(node, dict) else {}


def _comfy_model_inventory(server: str) -> dict[str, Any]:
    """Read model-folder listings without downloading or modifying model files."""
    folders = {
        "checkpoints": "/models/checkpoints",
        "loras": "/models/loras",
        "clip_vision": "/models/clip_vision",
        "ipadapter": "/models/ipadapter",
        "vae": "/models/vae",
        "diffusion_models": "/models/diffusion_models",
        "text_encoders": "/models/text_encoders",
        "latent_upscale_models": "/models/latent_upscale_models",
    }
    inventory: dict[str, Any] = {}
    for key, endpoint in folders.items():
        try:
            payload, _ = _comfy_get(server, endpoint)
            files = payload if isinstance(payload, list) else []
            inventory[key] = {"status": "listed", "files": [str(item) for item in files if isinstance(item, str)]}
        except RuntimeError as exc:
            inventory[key] = {"status": "unavailable", "files": [], "detail": str(exc)}
    return inventory


def _node_input_schema(node: dict[str, Any]) -> dict[str, Any]:
    """Summarize actual ComfyUI /object_info inputs, retaining choice lists."""
    inputs = node.get("input", {}) if isinstance(node, dict) else {}
    summary: dict[str, Any] = {}
    for group in ("required", "optional"):
        entries = inputs.get(group, {}) if isinstance(inputs, dict) else {}
        if not isinstance(entries, dict):
            continue
        for name, spec in entries.items():
            first = spec[0] if isinstance(spec, list) and spec else None
            choices = first if isinstance(first, list) else None
            input_kind = first if isinstance(first, str) else None
            options = spec[1] if isinstance(spec, list) and len(spec) > 1 and isinstance(spec[1], dict) else {}
            summary[name] = {"group": group, "input_kind": input_kind, "choices": choices, "options": options}
    return summary

def _reference_conditioning_capabilities(server: str) -> dict[str, Any]:
    unified = _optional_comfy_node_info(server, "IPAdapterUnifiedLoader")
    advanced = _optional_comfy_node_info(server, "IPAdapterAdvanced")
    wan_i2v = _optional_comfy_node_info(server, "Wan22ImageToVideoLatent")
    wan_inputs = wan_i2v.get("input", {})
    wan_input_names = set(wan_inputs.get("required", {})) | set(wan_inputs.get("optional", {}))
    ipadapter_nodes = bool(unified and advanced)
    model_inventory = _comfy_model_inventory(server)
    required_models = {key: model_inventory.get(key, {}).get("files", []) for key in ("checkpoints", "ipadapter", "clip_vision")}
    inventory_complete = all(model_inventory.get(key, {}).get("status") == "listed" for key in ("checkpoints", "ipadapter", "clip_vision"))
    inventory_has_candidates = all(required_models[key] for key in required_models)
    if not ipadapter_nodes:
        ipadapter_status = "required_custom_nodes_not_detected"
    elif not inventory_complete:
        ipadapter_status = "nodes_detected_model_inventory_incomplete"
    elif not inventory_has_candidates:
        ipadapter_status = "nodes_detected_required_model_files_missing"
    else:
        ipadapter_status = "candidate_files_detected_compatibility_unverified"
    return {
        "ipadapter": {
            "nodes_available": ipadapter_nodes,
            "unified_loader_available": bool(unified),
            "advanced_apply_available": bool(advanced),
            "status": ipadapter_status,
            "node_input_schemas": {"IPAdapterUnifiedLoader": _node_input_schema(unified), "IPAdapterAdvanced": _node_input_schema(advanced)},
            "model_inventory": model_inventory,
            "candidate_file_counts": {key: len(value) for key, value in required_models.items()},
            "inventory_complete": inventory_complete,
            "candidate_files_detected": inventory_has_candidates,
            "scope": "Read-only structural inventory only. Checkpoint architecture, adapter-to-checkpoint compatibility, CLIP Vision pairing, preset correctness and multi-image semantics still require explicit verification and a real workflow test. File presence is not proof of compatibility.",
        },
        "wan22_i2v": {
            "node_available": bool(wan_i2v),
            "start_image_input_available": "start_image" in wan_input_names,
            "supports_multiple_reference_images": False,
            "status": "single_start_image_only" if wan_i2v and "start_image" in wan_input_names else "node_or_start_image_input_not_detected",
            "scope": "The inspected Wan 2.2 I2V node exposes one start_image input. IPAdapter node presence does not establish Wan model compatibility.",
        },
    }


def _hunyuan_video15_capabilities(server: str, model_inventory: dict[str, Any]) -> dict[str, Any]:
    """Read-only HunyuanVideo 1.5 I2V node and model-file compatibility inventory."""
    required_nodes = (
        "HunyuanVideo15ImageToVideo", "DualCLIPLoader", "UNETLoader",
        "VAELoader", "CLIPVisionLoader", "CLIPVisionEncode",
        "ModelSamplingSD3", "SamplerCustomAdvanced", "CreateVideo", "SaveVideo",
    )
    node_info = {name: _optional_comfy_node_info(server, name) for name in required_nodes}
    required_files = {
        "diffusion_models": ["hunyuanvideo1.5_480p_i2v_step_distilled_fp8_scaled.safetensors"],
        "text_encoders": ["qwen_2.5_vl_7b_fp8_scaled.safetensors",
                          "byt5_small_glyphxl_fp16.safetensors"],
        "clip_vision": ["sigclip_vision_patch14_384.safetensors"],
        "vae": ["hunyuanvideo15_vae_fp16.safetensors"],
    }
    missing_files: list[dict[str, str]] = []
    found_files: list[dict[str, str]] = []
    for folder, filenames in required_files.items():
        listed = model_inventory.get(folder, {})
        available = set(listed.get("files", [])) if isinstance(listed, dict) else set()
        for filename in filenames:
            row = {"folder": folder, "filename": filename}
            (found_files if filename in available else missing_files).append(row)
    missing_nodes = [name for name, info in node_info.items() if not info]
    folders_available = all(
        isinstance(model_inventory.get(folder), dict)
        and model_inventory[folder].get("status") == "listed"
        for folder in required_files
    )
    if missing_nodes:
        status = "required_nodes_missing"
    elif not folders_available:
        status = "model_inventory_incomplete"
    elif missing_files:
        status = "required_model_files_missing"
    else:
        status = "runtime_components_detected_unverified"
    return {
        "status": status,
        "task": "image-to-video",
        "resolution_target": "480p",
        "candidate_model": "hunyuanvideo1.5_480p_i2v_step_distilled_fp8_scaled.safetensors",
        "workflow_validation_status": "not_validated",
        "workflow_validation_note": (
            "The linked Comfy-Org 720p visual workflow uses "
            "hunyuanvideo1.5_720p_i2v_fp16.safetensors, not this 480p step-distilled "
            "candidate. It is a visual-editor graph, not a validated API workflow "
            "for this Studio adapter. Do not infer workflow compatibility from "
            "node or model-file presence."
        ),
        "required_nodes": list(required_nodes),
        "missing_nodes": missing_nodes,
        "node_input_schemas": {
            name: _node_input_schema(info) for name, info in node_info.items() if info
        },
        "required_model_files": required_files,
        "found_model_files": found_files,
        "missing_model_files": missing_files,
        "model_inventory_complete": folders_available,
        "hardware_requirement_note": (
            "Tencent documents a minimum 14 GB NVIDIA GPU with model offloading. "
            "This inspection reports each device independently and does not add VRAM "
            "across multiple GPUs or claim that a multi-GPU setup is supported."
        ),
        "scope": (
            "Read-only node-schema and filename inventory. Presence does not prove "
            "checkpoint loading, graph execution, GPU fit, or visual quality. "
            "No files were downloaded and no generation was submitted."
        ),
    }


def inspect_comfyui(server: str = "http://127.0.0.1:8188") -> dict[str, Any]:
    """Inspect a local ComfyUI instance, model loader and reference-conditioning capabilities."""
    server = _comfy_server_url(server)
    stats, _ = _comfy_get(server, "/system_stats")
    node_info, _ = _comfy_get(server, "/object_info/CheckpointLoaderSimple")
    loader = node_info.get("CheckpointLoaderSimple", {}) if isinstance(node_info, dict) else {}
    inputs = loader.get("input", {}).get("required", {})
    checkpoint_options = inputs.get("ckpt_name", [[]])[0] if inputs else []
    reference_conditioning = _reference_conditioning_capabilities(server)
    model_inventory = reference_conditioning.get("ipadapter", {}).get("model_inventory", {})
    hunyuan_video15 = _hunyuan_video15_capabilities(server, model_inventory)
    devices = stats.get("devices", []) if isinstance(stats, dict) else []
    return {
        "status": "connected",
        "server": server,
        "comfyui_version": stats.get("system", {}).get("comfyui_version"),
        "python_version": stats.get("system", {}).get("python_version"),
        "devices": [{"name": item.get("name"), "type": item.get("type"),
                     "vram_total": item.get("vram_total"), "vram_free": item.get("vram_free")}
                    for item in devices],
        "checkpoint_loader_available": bool(loader),
        "installed_checkpoints": checkpoint_options if isinstance(checkpoint_options, list) else [],
        "reference_conditioning": reference_conditioning,
        "hunyuan_video15_i2v": hunyuan_video15,
        "runtime_verified": True,
        "limitations": [
            "This confirms the local ComfyUI API and standard checkpoint loader respond.",
            "Reference-node detection is structural only; it does not validate adapter weights, checkpoint-family compatibility, or generated identity consistency.",
            "The Wan 2.2 I2V node currently exposes one start_image input; no multi-image Wan I2V support is claimed.",
        ],
    }


def _inventory_model(root: Path, model_path: str, allowed_kinds: set[str]) -> dict[str, Any]:
    inventory_file = root / INVENTORY_FILE
    if not inventory_file.is_file():
        raise ValueError("Run a local resource scan before testing a model.")
    inventory = json.loads(inventory_file.read_text(encoding="utf-8"))
    matches = [item for item in inventory.get("models", []) if item.get("path") == model_path]
    if len(matches) != 1:
        raise ValueError("Selected model is not present exactly once in the latest inventory.")
    model = matches[0]
    if model.get("kind") not in allowed_kinds:
        raise ValueError("Selected inventory file is not classified for this smoke-test type.")
    supplied = Path(model_path)
    resolved = supplied.resolve() if supplied.is_absolute() else (root / supplied).resolve()
    if not resolved.is_file():
        raise ValueError("Selected model file is no longer available at its inventoried path.")
    return {**model, "_resolved_path": resolved}


def _download_comfy_output(server: str, output_uri: str, destination: Path,
                           maximum: int, allowed_suffixes: set[str]) -> dict[str, Any]:
    from urllib.parse import urlsplit, parse_qs
    from urllib.request import Request, urlopen

    parsed_server, parsed_output = urlsplit(server), urlsplit(output_uri)
    if (parsed_output.scheme, parsed_output.hostname, parsed_output.port) != (
        parsed_server.scheme, parsed_server.hostname, parsed_server.port
    ):
        raise RuntimeError("ComfyUI returned an output URL outside the configured local server.")
    query = parse_qs(parsed_output.query)
    filename = query.get("filename", [""])[0]
    suffix = Path(filename).suffix.lower()
    if suffix not in allowed_suffixes or Path(filename).name != filename:
        raise RuntimeError("ComfyUI returned an unsupported or unsafe output filename.")
    request = Request(output_uri)
    with urlopen(request, timeout=COMFYUI_TIMEOUT_SECONDS) as response:
        content = response.read(maximum + 1)
        content_type = response.headers.get("Content-Type", "")
    if len(content) > maximum:
        raise RuntimeError("Generated media exceeded the smoke-test output size limit.")
    if not content:
        raise RuntimeError("ComfyUI returned an empty media file.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination = destination.with_suffix(suffix)
    destination.write_bytes(content)
    return {"path": str(destination), "size_bytes": len(content), "content_type": content_type}


def run_comfyui_image_smoke_test(root: str | Path, model_path: str, prompt: str,
                                  server: str = "http://127.0.0.1:8188",
                                  width: int = 512, height: int = 512) -> dict[str, Any]:
    """Run a deliberately small txt2img test with an inventoried ComfyUI checkpoint."""
    from urllib.parse import quote
    from generation.comfyui import ComfyUIImageAdapter
    from generation.image import ImageGenerationRequest

    project = Path(root).resolve()
    server = _comfy_server_url(server)
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 500:
        raise ValueError("image test prompt must contain 1-500 characters")
    if width not in {256, 384, 512} or height not in {256, 384, 512}:
        raise ValueError("smoke-test image dimensions must be 256, 384 or 512 pixels.")
    model = _inventory_model(project, model_path, {"image_checkpoint", "checkpoint"})
    path: Path = model["_resolved_path"]
    checkpoint_root = next((parent for parent in path.parents if parent.name.lower() == "checkpoints"), None)
    if checkpoint_root is None:
        raise ValueError("Image smoke test requires a checkpoint inside a ComfyUI checkpoints folder.")
    checkpoint = path.relative_to(checkpoint_root).as_posix()
    inspection = inspect_comfyui(server)
    if not inspection["checkpoint_loader_available"]:
        raise RuntimeError("ComfyUI standard CheckpointLoaderSimple node is unavailable.")
    if checkpoint not in inspection["installed_checkpoints"]:
        raise RuntimeError(f"Selected checkpoint '{checkpoint}' is not listed by this ComfyUI instance.")
    request = ImageGenerationRequest(
        job_id="smoke-image", project_id="local-smoke-test", asset_id="smoke-image",
        subject_type="smoke_test", subject_id="local", prompt=prompt.strip(),
        negative_prompt="blurry, malformed, low quality", width=width, height=height, seed=123456,
    )
    adapter = ComfyUIImageAdapter(server=server, checkpoint=checkpoint, steps=4, cfg=5.0,
                                  timeout=180, poll_interval=1.0)
    result = adapter.generate(request)
    import hashlib
    digest = hashlib.sha256((model_path + prompt).encode("utf-8")).hexdigest()[:12]
    downloaded = _download_comfy_output(server, result.output_uri or "",
        project / OUTPUT_DIR / f"comfyui-image-{digest}", MAX_IMAGE_BYTES,
        {".png", ".jpg", ".jpeg", ".webp"})
    media_path = Path(downloaded["path"])
    header = media_path.read_bytes()[:16]
    valid = (header.startswith(b"\x89PNG\r\n\x1a\n") or
             header.startswith(b"\xff\xd8\xff") or
             header.startswith(b"RIFF") and header[8:12] == b"WEBP")
    if not valid:
        media_path.unlink(missing_ok=True)
        raise RuntimeError("ComfyUI output was downloaded but is not a recognized PNG, JPEG or WebP image.")
    report = {
        "status": "smoke_test_passed", "engine": "comfyui-image", "model_path": model_path,
        "checkpoint": checkpoint, "output_path": str(media_path.relative_to(project)),
        "output_size_bytes": downloaded["size_bytes"], "width": width, "height": height,
        "steps": 4, "seed": 123456, "runtime_verified": True,
        "limitations": ["This confirms one small txt2img request completed and returned a readable image file.",
                        "It does not establish production quality, prompt adherence, identity consistency or peak VRAM requirements."],
    }
    report_path = project / OUTPUT_DIR / f"comfyui-image-{digest}.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def _run_comfyui_video_smoke_test(root: str | Path, model_path: str, workflow_template_path: str,
                                  prompt: str, server: str = "http://127.0.0.1:8188") -> dict[str, Any]:
    """Run a short clip through an operator-supplied ComfyUI API workflow template."""
    from generation.video import ComfyUIWorkflowVideoAdapter, VideoGenerationRequest
    from urllib.parse import urlsplit

    project = Path(root).resolve()
    server = _comfy_server_url(server)
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 500:
        raise ValueError("video test prompt must contain 1-500 characters")
    template_path = Path(workflow_template_path)
    if template_path.is_absolute():
        raise ValueError("workflow template path must be relative to the studio project.")
    template_file = (project / template_path).resolve()
    if not template_file.is_relative_to(project) or not template_file.is_file():
        raise ValueError("workflow template must be an existing file inside the project.")
    if template_file.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("workflow template exceeds the 2 MB safety limit.")
    model = _inventory_model(project, model_path, {"video_model"})
    template = json.loads(template_file.read_text(encoding="utf-8"))
    serialized = json.dumps(template.get("workflow", {}), ensure_ascii=False)
    bindings = template.get("bindings", {})
    if not isinstance(bindings, dict) or "prompt" not in bindings:
        raise ValueError("Video workflow template must bind the prompt input.")
    if not ("frames" in bindings or ("duration_seconds" in bindings and "fps" in bindings)):
        raise ValueError("Video smoke-test workflow must bind frames, or both duration_seconds and fps, to keep the test short.")
    if "width" not in bindings or "height" not in bindings:
        raise ValueError("Video smoke-test workflow must bind width and height so the test stays at 512x512.")
    if model["name"] not in serialized:
        raise ValueError("The supplied workflow does not visibly reference the selected inventoried video model filename.")
    request = VideoGenerationRequest(
        job_id="smoke-video", project_id="local-smoke-test", scene_id="smoke",
        shot_id="smoke-video", prompt=prompt.strip(), duration_seconds=1.0,
        width=512, height=512, fps=8, seed=123456,
    )
    adapter = ComfyUIWorkflowVideoAdapter(template, server=server, timeout=600,
                                          poll_interval=2, model_name=model["name"])
    result = adapter.generate(request)
    if not result.output_uri:
        raise RuntimeError("ComfyUI did not return a video output URL.")
    import hashlib
    digest = hashlib.sha256((model_path + workflow_template_path + prompt).encode("utf-8")).hexdigest()[:12]
    downloaded = _download_comfy_output(server, result.output_uri,
        project / OUTPUT_DIR / f"comfyui-video-{digest}", MAX_VIDEO_BYTES,
        {".mp4", ".webm", ".mov", ".mkv"})
    output = Path(downloaded["path"])
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        output.unlink(missing_ok=True)
        raise RuntimeError("ffprobe is required to verify the generated video container and streams.")
    try:
        probe = subprocess.run([ffprobe, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,width,height", "-of", "json", str(output)],
            capture_output=True, text=True, timeout=20, check=False)
    except subprocess.TimeoutExpired as exc:
        output.unlink(missing_ok=True)
        raise RuntimeError("ffprobe timed out while inspecting the generated video.") from exc
    if probe.returncode != 0:
        output.unlink(missing_ok=True)
        raise RuntimeError("ffprobe could not read the generated video output.")
    details = json.loads(probe.stdout or "{}")
    streams = details.get("streams", [])
    if not any(stream.get("codec_type") == "video" for stream in streams):
        output.unlink(missing_ok=True)
        raise RuntimeError("Generated output contains no video stream.")
    report = {
        "status": "smoke_test_passed", "engine": "comfyui-video", "model_path": model_path,
        "workflow_template": workflow_template_path, "workflow_template_path": workflow_template_path,
        "workflow_template_sha256": hashlib.sha256(template_file.read_bytes()).hexdigest(),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "output_path": str(output.relative_to(project)),
        "output_size_bytes": downloaded["size_bytes"], "streams": streams,
        "duration_seconds": details.get("format", {}).get("duration"),
        "runtime_verified": True,
        "limitations": ["This confirms one short workflow completed and produced a file with a video stream.",
                        "It does not assess visual quality, temporal consistency, audio, identity consistency or performance at production resolution."],
    }
    report_path = project / OUTPUT_DIR / f"comfyui-video-{digest}.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def run_comfyui_video_smoke_test(root: str | Path, model_path: str, workflow_template_path: str,
                                  prompt: str, server: str = "http://127.0.0.1:8188") -> dict[str, Any]:
    """Run a video smoke test and persist a revision-bound failure record on errors."""
    project = Path(root).resolve()
    try:
        return _run_comfyui_video_smoke_test(project, model_path, workflow_template_path, prompt, server)
    except Exception as exc:
        supplied = Path(workflow_template_path)
        if not supplied.is_absolute():
            template_file = (project / supplied).resolve()
            if template_file.is_relative_to(project) and template_file.is_file():
                digest = hashlib.sha256(template_file.read_bytes()).hexdigest()
                completed = datetime.now(timezone.utc).isoformat()
                failure = {
                    "status": "failed", "engine": "comfyui-video", "model_path": model_path,
                    "workflow_template": workflow_template_path,
                    "workflow_template_path": workflow_template_path,
                    "workflow_template_sha256": digest, "completed_at": completed,
                    "runtime_verified": False, "error": str(exc)[:2000],
                }
                report_name = "comfyui-video-failure-" + hashlib.sha256(
                    (workflow_template_path + completed).encode("utf-8")
                ).hexdigest()[:12] + ".json"
                (project / OUTPUT_DIR).mkdir(parents=True, exist_ok=True)
                (project / OUTPUT_DIR / report_name).write_text(
                    json.dumps(failure, indent=2, ensure_ascii=False), encoding="utf-8"
                )
        raise
