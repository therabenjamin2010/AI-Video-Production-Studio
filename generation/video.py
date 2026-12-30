"""Provider-neutral video-generation requests and ComfyUI workflow-template adapter.

The adapter intentionally consumes a user-supplied ComfyUI API workflow JSON file.
Video model/custom-node graphs differ, so the project does not pretend one graph
works for Wan, LTX-Video, HunyuanVideo, or every ComfyUI installation.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, replace as dataclass_replace
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

from production.video_quality import get_video_quality_profile


@dataclass(frozen=True)
class VideoGenerationRequest:
    job_id: str
    project_id: str
    scene_id: str
    shot_id: str
    prompt: str
    negative_prompt: str = ""
    duration_seconds: float = 5.0
    width: int = 832
    height: int = 480
    fps: int = 24
    seed: int | None = None
    reference_asset_ids: tuple[str, ...] = ()
    reference_image_filename: str | None = None
    reference_image_asset_id: str | None = None
    consistency_profile_id: str | None = None
    quality_mode: str = "balanced"
    reference_image_path: str | None = None
    reference_image_source: str | None = None
    control_video_path: str | None = None
    control_video_filename: str | None = None
    control_video_source: str | None = None
    control_video_mode: str = "rgb"

    def validate(self) -> None:
        for field in ("job_id", "project_id", "scene_id", "shot_id", "prompt"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} must be a non-empty string")
        if not 0.1 <= self.duration_seconds <= 600:
            raise ValueError("duration_seconds must be between 0.1 and 600")
        if not 64 <= self.width <= 4096 or not 64 <= self.height <= 4096:
            raise ValueError("width and height must be between 64 and 4096")
        if not 1 <= self.fps <= 120:
            raise ValueError("fps must be between 1 and 120")
        if self.seed is not None and self.seed < 0:
            raise ValueError("seed cannot be negative")
        if self.reference_image_path:
            image_path = Path(self.reference_image_path)
            if not image_path.is_file():
                raise ValueError("reference_image_path must point to an existing local image file")
            if image_path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
                raise ValueError("reference image must be PNG, JPG, JPEG or WebP")
            if image_path.stat().st_size > 25 * 1024 * 1024:
                raise ValueError("reference image must be 25 MiB or smaller")
        if self.reference_image_filename:
            name = self.reference_image_filename
            image_name = PurePosixPath(name)
            if image_name.is_absolute() or ".." in image_name.parts or not image_name.parts:
                raise ValueError("reference_image_filename must be a safe path inside ComfyUI's input folder")
        if self.control_video_path:
            control_path = Path(self.control_video_path)
            if not control_path.is_file() or control_path.suffix.lower() != ".mp4":
                raise ValueError("control_video_path must point to an existing MP4 file")
            size = control_path.stat().st_size
            if size <= 12 or size > 512 * 1024 * 1024:
                raise ValueError("control video must be non-empty and no larger than 512 MiB")
            with control_path.open("rb") as stream:
                if stream.read(12)[4:8] != b"ftyp":
                    raise ValueError("control_video_path does not have a valid MP4 signature")
        if self.control_video_filename:
            control_name = PurePosixPath(self.control_video_filename)
            if control_name.is_absolute() or ".." in control_name.parts or control_name.suffix.lower() != ".mp4":
                raise ValueError("control_video_filename must be a safe MP4 path inside ComfyUI's input folder")
        if self.control_video_mode not in {"rgb", "depth", "pose", "edge"}:
            raise ValueError("control_video_mode must be rgb, depth, pose or edge")
        if self.reference_image_asset_id is not None and (
                not isinstance(self.reference_image_asset_id, str) or not self.reference_image_asset_id.strip()):
            raise ValueError("reference_image_asset_id must be a non-empty string when provided")
        if any(not isinstance(item, str) or not item.strip() for item in self.reference_asset_ids):
            raise ValueError("reference_asset_ids must contain non-empty strings")

    @property
    def frame_count(self) -> int:
        return max(1, round(self.duration_seconds * self.fps))

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["reference_asset_ids"] = list(self.reference_asset_ids)
        data["frame_count"] = self.frame_count
        return data


@dataclass(frozen=True)
class VideoGenerationResult:
    job_id: str
    backend: str
    status: str
    output_uri: str | None = None
    model_name: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class VideoGenerationAdapter(Protocol):
    name: str

    def generate(self, request: VideoGenerationRequest) -> VideoGenerationResult:
        ...


class VideoGenerationError(RuntimeError):
    """Raised when a video backend cannot accept or complete a job."""


def _set_path(document: dict[str, Any], dotted_path: str, value: Any) -> None:
    parts = dotted_path.split(".")
    current: Any = document
    for part in parts[:-1]:
        key: Any = int(part) if isinstance(current, list) and part.isdigit() else part
        if not isinstance(current, (dict, list)) or key not in current:
            raise ValueError(f"workflow binding path does not exist: {dotted_path}")
        current = current[key]
    last: Any = int(parts[-1]) if isinstance(current, list) and parts[-1].isdigit() else parts[-1]
    if not isinstance(current, (dict, list)) or last not in current:
        raise ValueError(f"workflow binding path does not exist: {dotted_path}")
    current[last] = value


def _constrain_frame_count(frame_count: int, constraint: dict[str, Any] | None) -> int:
    """Round up to a model's required temporal frame pattern when declared."""
    if constraint is None:
        return frame_count
    if not isinstance(constraint, dict):
        raise ValueError("frame_count_constraint must be an object")
    multiple = constraint.get("multiple")
    offset = constraint.get("offset", 0)
    if (not isinstance(multiple, int) or multiple < 1
            or not isinstance(offset, int) or offset < 0 or offset >= multiple):
        raise ValueError("frame_count_constraint requires valid positive multiple and offset")
    remainder = (frame_count - offset) % multiple
    return frame_count if remainder == 0 else frame_count + (multiple - remainder)


def _validate_i2v_reference_connection(template: dict[str, Any], workflow: dict[str, Any]) -> None:
    """Fail closed unless the bound reference image reaches the declared I2V input."""
    if template.get("task") != "image-to-video":
        return
    bindings = template.get("bindings") or {}
    image_binding = bindings.get("reference_image_filename")
    if not isinstance(image_binding, str):
        raise ValueError("image-to-video workflow must bind reference_image_filename")
    parts = image_binding.split(".")
    if len(parts) != 3 or parts[1:] != ["inputs", "image"]:
        raise ValueError("image-to-video reference binding must target a LoadImage.inputs.image field")
    loader_id = parts[0]
    loader = workflow.get(loader_id)
    if not isinstance(loader, dict) or loader.get("class_type") != "LoadImage":
        raise ValueError("image-to-video reference binding does not target a LoadImage node")

    # Model-specific graph topology belongs to the workflow template, not this
    # provider-neutral adapter. Keep the Wan topology as a legacy fallback.
    conditioning = template.get("reference_conditioning") or {}
    target = conditioning.get("workflow_input") or {
        "node_class": "Wan22ImageToVideoLatent",
        "input": "start_image",
        "output_index": 0,
    }
    if not isinstance(target, dict):
        raise ValueError("reference_conditioning.workflow_input must be an object")
    node_class = target.get("node_class")
    input_name = target.get("input")
    output_index = target.get("output_index", 0)
    if (not isinstance(node_class, str) or not node_class.strip()
            or not isinstance(input_name, str) or not input_name.strip()
            or isinstance(output_index, bool) or not isinstance(output_index, int) or output_index < 0):
        raise ValueError("reference_conditioning.workflow_input requires node_class, input and a non-negative output_index")

    connected = any(
        isinstance(node, dict)
        and node.get("class_type") == node_class
        and isinstance(node.get("inputs"), dict)
        and node["inputs"].get(input_name) == [loader_id, output_index]
        for node in workflow.values()
    )
    if not connected:
        raise ValueError(
            f"image-to-video reference LoadImage node is not connected to "
            f"{node_class}.{input_name}"
        )



def validate_vace_video_template(template: dict[str, Any], workflow: dict[str, Any] | None = None) -> None:
    """Validate the native ComfyUI video → frames → optional preprocessing → VACE route."""
    if not isinstance(template, dict) or template.get("task") != "vace-video-control":
        raise ValueError("VACE control adapter requires task='vace-video-control'")
    graph = workflow if workflow is not None else template.get("workflow")
    bindings, contract = template.get("bindings"), template.get("video_control")
    if not isinstance(graph, dict) or not isinstance(bindings, dict) or not isinstance(contract, dict):
        raise ValueError("VACE template requires workflow, bindings and video_control contract")
    loader, extractor, conditioning = contract.get("loader"), contract.get("frame_extractor"), contract.get("conditioning")
    preprocessor = contract.get("preprocessor")
    preprocessing_chain = contract.get("preprocessing_chain", [])
    if not isinstance(preprocessing_chain, list):
        raise ValueError("VACE preprocessing_chain must be a list")
    if not all(isinstance(item, dict) for item in (loader, extractor, conditioning)):
        raise ValueError("VACE video_control requires loader, frame_extractor and conditioning declarations")
    loader_id, loader_class = loader.get("node_id"), loader.get("node_class")
    filename_input, loader_output = loader.get("filename_input", "file"), loader.get("output_index", 0)
    extractor_id, extractor_class = extractor.get("node_id"), extractor.get("node_class")
    extractor_input, extractor_output = extractor.get("input", "video"), extractor.get("output_index", 0)
    target_id, target_class = conditioning.get("node_id"), conditioning.get("node_class", "WanVaceToVideo")
    target_input = conditioning.get("input", "control_video")
    fields = (loader_id, loader_class, filename_input, extractor_id, extractor_class, extractor_input,
              target_id, target_class, target_input)
    if not all(isinstance(value, str) and value.strip() for value in fields):
        raise ValueError("VACE loader, frame extractor and conditioning declarations need non-empty IDs/classes/inputs")
    for label, value in (("loader output_index", loader_output), ("frame_extractor output_index", extractor_output)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"VACE {label} must be a non-negative integer")
    if bindings.get("control_video_filename") != f"{loader_id}.inputs.{filename_input}":
        raise ValueError("VACE control_video_filename binding must target the declared video loader filename input")
    loader_node, extractor_node, target_node = graph.get(loader_id), graph.get(extractor_id), graph.get(target_id)
    if not isinstance(loader_node, dict) or loader_node.get("class_type") != loader_class:
        raise ValueError("VACE video loader declaration does not match the workflow node")
    if not isinstance(extractor_node, dict) or extractor_node.get("class_type") != extractor_class:
        raise ValueError("VACE frame extractor declaration does not match the workflow node")
    if extractor_node.get("inputs", {}).get(extractor_input) != [loader_id, loader_output]:
        raise ValueError("VACE frame extractor is not connected to the declared video loader")
    source_id, source_output = extractor_id, extractor_output
    chain = preprocessing_chain or ([preprocessor] if preprocessor is not None else [])
    if preprocessing_chain and preprocessor is not None:
        raise ValueError("Use preprocessing_chain or legacy preprocessor, not both")
    for index, step in enumerate(chain):
        if not isinstance(step, dict):
            raise ValueError("Each VACE preprocessing_chain entry must be an object")
        pre_id, pre_class = step.get("node_id"), step.get("node_class")
        pre_input, pre_output = step.get("input", "image"), step.get("output_index", 0)
        if not all(isinstance(value, str) and value.strip() for value in (pre_id, pre_class, pre_input)):
            raise ValueError("VACE preprocessing step requires node_id, node_class and input")
        if isinstance(pre_output, bool) or not isinstance(pre_output, int) or pre_output < 0:
            raise ValueError("VACE preprocessing output_index must be a non-negative integer")
        pre_node = graph.get(pre_id)
        if not isinstance(pre_node, dict) or pre_node.get("class_type") != pre_class:
            raise ValueError("VACE preprocessing declaration does not match the workflow node")
        if pre_node.get("inputs", {}).get(pre_input) != [source_id, source_output]:
            raise ValueError(f"VACE preprocessing step {index + 1} is not connected to the previous frame sequence")
        source_id, source_output = pre_id, pre_output
    if not isinstance(target_node, dict) or target_node.get("class_type") != target_class or target_class != "WanVaceToVideo":
        raise ValueError("VACE conditioning node must be the declared WanVaceToVideo node")
    if target_node.get("inputs", {}).get(target_input) != [source_id, source_output]:
        raise ValueError("VACE control frames are not connected to WanVaceToVideo.control_video")

def build_bound_workflow(template: dict[str, Any], request: VideoGenerationRequest) -> dict[str, Any]:
    """Copy an API workflow and set values using explicit dotted-path bindings."""
    request.validate()
    workflow = template.get("workflow")
    bindings = template.get("bindings")
    if not isinstance(workflow, dict) or not workflow:
        raise ValueError("workflow template must contain a non-empty workflow object")
    if not isinstance(bindings, dict) or not bindings:
        raise ValueError("workflow template must contain explicit bindings")
    seed = request.seed if request.seed is not None else int(time.time_ns() % (2**31))
    values = {
        "prompt": request.prompt,
        "negative_prompt": request.negative_prompt,
        "seed": seed,
        "width": request.width,
        "height": request.height,
        "fps": request.fps,
        "duration_seconds": request.duration_seconds,
        "frames": _constrain_frame_count(request.frame_count, template.get("frame_count_constraint")),
        "reference_image_filename": request.reference_image_filename or "",
        "control_video_filename": request.control_video_filename or "",
        "steps": None,
        "cfg": None,
        "flow_shift": None,
    }
    result = json.loads(json.dumps(workflow))
    quality_profiles = template.get("quality_profiles")
    if quality_profiles is None:
        # Generic workflows still honour the user's selected effort level when
        # they expose an explicit sampling-steps binding. Never silently claim
        # Maximum Quality when the graph cannot accept that setting.
        generic_profile = get_video_quality_profile(request.quality_mode)
        if "steps" in bindings:
            values["steps"] = generic_profile["inference_steps"]
        elif request.quality_mode == "maximum":
            raise ValueError("Maximum Quality is unavailable for this workflow: it has no sampling-steps binding or declared quality profile")
    if quality_profiles is not None:
        if not isinstance(quality_profiles, dict) or request.quality_mode not in quality_profiles:
            raise ValueError(f"workflow does not declare quality mode: {request.quality_mode}")
        profile = quality_profiles[request.quality_mode]
        if not isinstance(profile, dict):
            raise ValueError("workflow quality profile must be an object")
        # A quality profile is an execution policy, not merely a validation ceiling.
        # Apply its target envelope while retaining the shot's requested aspect ratio.
        target_width = profile.get("width")
        target_height = profile.get("height")
        if isinstance(target_width, int) and isinstance(target_height, int):
            requested_ratio = request.width / request.height
            target_ratio = target_width / target_height
            if abs(requested_ratio - target_ratio) > 0.01:
                if requested_ratio >= target_ratio:
                    width = target_width
                    height = max(64, int(round((width / requested_ratio) / 8) * 8))
                    if height > target_height:
                        height = target_height
                        width = max(64, int(round((height * requested_ratio) / 8) * 8))
                else:
                    height = target_height
                    width = max(64, int(round((height * requested_ratio) / 8) * 8))
                    if width > target_width:
                        width = target_width
                        height = max(64, int(round((width / requested_ratio) / 8) * 8))
                values["width"], values["height"] = width, height
            else:
                values["width"], values["height"] = target_width, target_height
        if isinstance(profile.get("fps"), int):
            values["fps"] = profile["fps"]
        # Recompute temporal length at the profile's output frame rate so the
        # requested shot duration does not silently shrink or expand.
        values["frames"] = _constrain_frame_count(
            max(1, round(request.duration_seconds * values["fps"])),
            template.get("frame_count_constraint"),
        )
        dimension_multiple = template.get("dimension_multiple")
        if dimension_multiple is not None:
            if (not isinstance(dimension_multiple, int) or isinstance(dimension_multiple, bool)
                    or dimension_multiple < 1):
                raise ValueError("dimension_multiple must be a positive integer")
            for field in ("width", "height"):
                rounded = max(dimension_multiple, int(round(values[field] / dimension_multiple)) * dimension_multiple)
                maximum = profile.get(f"max_{field}")
                if maximum is not None:
                    rounded = min(rounded, (maximum // dimension_multiple) * dimension_multiple)
                values[field] = max(64, rounded)
        for field in ("width", "height", "fps"):
            maximum = profile.get(f"max_{field}")
            if maximum is not None and values[field] > maximum:
                raise ValueError(f"requested {field}={values[field]} exceeds this workflow profile limit of {maximum}")
        max_frames = profile.get("max_frames")
        if max_frames is not None and values["frames"] > max_frames:
            raise ValueError(f"requested {values['frames']} frames exceeds this workflow profile limit of {max_frames}; shorten the shot or select a compatible workflow")
        values.update({key: profile[key] for key in ("steps", "cfg", "flow_shift") if key in profile})
        for field in ("steps", "cfg", "flow_shift"):
            if field in profile and field not in bindings:
                raise ValueError("workflow quality profile declares " + field + " but has no " + field + " binding")
    for variable, path in bindings.items():
        if variable not in values:
            raise ValueError(f"unsupported workflow binding variable: {variable}")
        if not isinstance(path, str) or not path.strip():
            raise ValueError(f"binding path for {variable} must be a non-empty string")
        _set_path(result, path, values[variable])
    _validate_i2v_reference_connection(template, result)
    if template.get("task") == "vace-video-control":
        validate_vace_video_template(template, result)
        if not request.control_video_filename:
            raise ValueError("VACE video-control workflow requires a control video filename")
        if request.control_video_mode in {"depth", "pose", "edge"} and not (template.get("video_control", {}).get("preprocessor") or template.get("video_control", {}).get("preprocessing_chain")):
            raise ValueError(f"VACE {request.control_video_mode} mode requires a declared preprocessing node")
    return result


class MockVideoAdapter:
    """Offline validation adapter; it never creates or claims a video file."""
    name = "mock"

    def generate(self, request: VideoGenerationRequest) -> VideoGenerationResult:
        request.validate()
        return VideoGenerationResult(
            job_id=request.job_id, backend=self.name, status="simulated",
            message="Validated only; no video was generated and no output file exists.",
        )


def _is_video_output(media_kind: str, filename: str) -> bool:
    """Recognize ComfyUI video outputs, including SaveVideo's PreviewVideo history shape."""
    if media_kind in {"videos", "gifs"}:
        return True
    return media_kind == "images" and PurePosixPath(filename).suffix.lower() in {
        ".mp4", ".webm", ".mov", ".mkv", ".avi"
    }


class ComfyUIWorkflowVideoAdapter:
    """Execute a supplied ComfyUI API workflow template and collect video outputs."""

    name = "comfyui-workflow"

    def __init__(self, template: dict[str, Any], server: str = "http://127.0.0.1:8188",
                 timeout: float = 1800, poll_interval: float = 2.0, model_name: str | None = None,
                 progress_callback: Any | None = None):
        self.template = template
        self.server = server.rstrip("/")
        self.timeout = timeout
        self.poll_interval = poll_interval
        self.model_name = model_name or template.get("model_name")
        self.progress_callback = progress_callback
        if timeout <= 0 or poll_interval <= 0:
            raise ValueError("timeout and poll_interval must be positive")

    def _request(self, path: str, payload: dict[str, Any] | None = None) -> Any:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            self.server + path, data=data,
            headers={"Content-Type": "application/json"} if data is not None else {},
        )
        try:
            with urllib.request.urlopen(req, timeout=min(self.timeout, 30)) as response:
                raw = response.read()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise VideoGenerationError(f"Cannot reach ComfyUI at {self.server}: {exc}") from exc
        try:
            return json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise VideoGenerationError(f"ComfyUI returned invalid JSON for {path}") from exc

    def _upload_reference_image(self, image_path: str) -> str:
        path = Path(image_path)
        boundary = "----StudioImageUploadBoundary7MA4YWxkTrZu0gW"
        image_bytes = path.read_bytes()
        mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}[path.suffix.lower()]
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{path.name}\"\r\nContent-Type: {mime}\r\n\r\n".encode()
            + image_bytes
            + f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"type\"\r\n\r\ninput\r\n--{boundary}--\r\n".encode()
        )
        req = urllib.request.Request(self.server + "/upload/image", data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            with urllib.request.urlopen(req, timeout=min(self.timeout, 60)) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise VideoGenerationError(f"Could not upload reference image to ComfyUI: {exc}") from exc
        name = data.get("name")
        if not isinstance(name, str) or not name:
            raise VideoGenerationError(f"ComfyUI image upload returned no filename: {data}")
        subfolder = data.get("subfolder", "")
        return f"{subfolder}/{name}" if subfolder else name

    def _upload_control_video(self, video_path: str) -> str:
        path = Path(video_path)
        boundary = "----StudioVideoUploadBoundary7MA4YWxkTrZu0gW"
        payload = path.read_bytes()
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{path.name}\"\r\nContent-Type: video/mp4\r\n\r\n".encode()
            + payload
            + f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"type\"\r\n\r\ninput\r\n--{boundary}--\r\n".encode()
        )
        req = urllib.request.Request(self.server + "/upload/image", data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            with urllib.request.urlopen(req, timeout=min(self.timeout, 60)) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise VideoGenerationError(f"Could not upload VACE control video to ComfyUI input: {exc}") from exc
        name = data.get("name")
        if not isinstance(name, str) or not name:
            raise VideoGenerationError(f"ComfyUI control-video upload returned no filename: {data}")
        subfolder = data.get("subfolder", "")
        return f"{subfolder}/{name}" if subfolder else name

    def generate(self, request: VideoGenerationRequest) -> VideoGenerationResult:
        if self.template.get("task") == "image-to-video" and not (request.reference_image_path or request.reference_image_filename):
            raise ValueError("this image-to-video workflow requires a reference image")
        if self.template.get("task") == "vace-video-control" and not (request.control_video_path or request.control_video_filename):
            raise ValueError("VACE video-control workflow requires a Blender/control MP4 path or ComfyUI input filename")
        uploaded = self._upload_reference_image(request.reference_image_path) if request.reference_image_path else request.reference_image_filename
        if uploaded:
            request = dataclass_replace(request, reference_image_filename=uploaded)
        control_filename = self._upload_control_video(request.control_video_path) if request.control_video_path else request.control_video_filename
        if control_filename:
            request = dataclass_replace(request, control_video_filename=control_filename)
        workflow = build_bound_workflow(self.template, request)
        submitted = self._request("/prompt", {
            "prompt": workflow, "client_id": "ai-video-production-studio",
            "extra_data": {"project_id": request.project_id, "scene_id": request.scene_id,
                           "shot_id": request.shot_id, "job_id": request.job_id,
                           "reference_asset_ids": list(request.reference_asset_ids),
                           "selected_reference_asset_id": request.reference_image_asset_id,
                           "control_video_source": request.control_video_source,
                           "control_video_mode": request.control_video_mode},
        })
        prompt_id = submitted.get("prompt_id")
        if not prompt_id:
            raise VideoGenerationError(f"ComfyUI did not return prompt_id: {submitted}")
        if self.progress_callback:
            self.progress_callback({"stage": "queued", "prompt_id": str(prompt_id), "message": "ComfyUI accepted the video job."})
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            history = self._request("/history/" + urllib.parse.quote(str(prompt_id), safe=""))
            record = history.get(str(prompt_id), {})
            # A failed execution may still expose partial node outputs. Never
            # report one of those files as a successful completed video.
            status = record.get("status", {})
            if isinstance(status, dict) and status.get("status_str") == "error":
                raise VideoGenerationError(
                    f"ComfyUI generation failed for {prompt_id}: {status}"
                )
            # Intermediate outputs can appear before the queue item completes.
            # Only accept final media after ComfyUI reports explicit success.
            status_is_final_success = (
                not isinstance(status, dict)
                or not status
                or (status.get("status_str") == "success" and status.get("completed") is True)
            )
            if self.progress_callback:
                status = record.get("status", {})
                self.progress_callback({"stage": "processing", "prompt_id": str(prompt_id),
                    "comfyui_status": status.get("status_str", "running"),
                    "message": "ComfyUI is processing the video job."})
            if status_is_final_success:
                for node_id, node_output in record.get("outputs", {}).items():
                    # ComfyUI's native SaveVideo node emits PreviewVideo metadata under
                    # the history "images" key (with animated=true), not "videos".
                    # Only accept video file extensions from that key so still images
                    # can never be mistaken for completed video output.
                    for media_kind in ("videos", "gifs", "images"):
                        for media in node_output.get(media_kind, []):
                            filename = media.get("filename")
                            if not filename:
                                continue
                            if not _is_video_output(media_kind, filename):
                                continue
                            query = urllib.parse.urlencode({
                                "filename": filename, "subfolder": media.get("subfolder", ""),
                                "type": media.get("type", "output"),
                            })
                            return VideoGenerationResult(
                                job_id=request.job_id, backend=self.name, status="succeeded",
                                output_uri=f"{self.server}/view?{query}", model_name=self.model_name,
                                message=f"ComfyUI completed prompt {prompt_id}; media returned by output node {node_id}.",
                            )
                time.sleep(self.poll_interval)
        raise VideoGenerationError(f"Timed out waiting for ComfyUI prompt {prompt_id}")
