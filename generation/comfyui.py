"""ComfyUI HTTP adapter for local/open-source image generation."""
from __future__ import annotations
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any
from pathlib import Path
from generation.image import ImageGenerationRequest, ImageGenerationResult

class ComfyUIError(RuntimeError):
    """Raised when ComfyUI cannot accept or complete a generation request."""

def build_comfyui_workflow(request: ImageGenerationRequest, checkpoint: str,
                           steps: int = 24, cfg: float = 7.0,
                           sampler: str = "euler", scheduler: str = "normal") -> dict[str, Any]:
    """Build txt2img or reference-image img2img workflow with optional LoRA."""
    request.validate()
    if not checkpoint.strip():
        raise ValueError("checkpoint must be a non-empty model filename")
    if steps < 1 or steps > 150:
        raise ValueError("steps must be between 1 and 150")
    if cfg <= 0 or cfg > 30:
        raise ValueError("cfg must be greater than 0 and at most 30")
    seed = request.seed if request.seed is not None else int(time.time_ns() % (2**31))
    model_source: list[Any] = ["1", 0]
    clip_source: list[Any] = ["1", 1]
    workflow: dict[str, Any] = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}}}
    if request.lora_name:
        workflow["8"] = {"class_type": "LoraLoader", "inputs": {
            "model": model_source, "clip": clip_source, "lora_name": request.lora_name,
            "strength_model": request.lora_model_strength, "strength_clip": request.lora_clip_strength}}
        model_source, clip_source = ["8", 0], ["8", 1]
    workflow.update({
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": request.prompt, "clip": clip_source}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": request.negative_prompt, "clip": clip_source}},
    })
    if request.reference_image_filename:
        workflow["4"] = {"class_type": "LoadImage", "inputs": {"image": request.reference_image_filename}}
        workflow["9"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["4", 0], "vae": ["1", 2]}}
        latent_source, denoise = ["9", 0], request.reference_strength
    else:
        workflow["4"] = {"class_type": "EmptyLatentImage", "inputs": {
            "width": request.width, "height": request.height, "batch_size": 1}}
        latent_source, denoise = ["4", 0], 1.0
    workflow.update({
        "5": {"class_type": "KSampler", "inputs": {
            "seed": seed, "steps": steps, "cfg": cfg, "sampler_name": sampler,
            "scheduler": scheduler, "denoise": denoise, "model": model_source,
            "positive": ["2", 0], "negative": ["3", 0], "latent_image": latent_source}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {
            "filename_prefix": f"ai_video_studio/{request.asset_id}", "images": ["6", 0]}},
    })
    return workflow

class ComfyUIImageAdapter:
    """Submit a workflow to ComfyUI and wait for its generated image metadata."""
    name = "comfyui"

    def __init__(self, server: str = "http://127.0.0.1:8188", checkpoint: str = "",
                 steps: int = 24, cfg: float = 7.0, sampler: str = "euler",
                 scheduler: str = "normal", timeout: float = 600,
                 poll_interval: float = 2.0, client_id: str = "ai-video-production-studio",
                 progress_callback: Any | None = None):
                 output_dir: str | Path | None = None):
        self.server, self.checkpoint = server.rstrip("/"), checkpoint
        self.steps, self.cfg, self.sampler, self.scheduler = steps, cfg, sampler, scheduler
        self.timeout, self.poll_interval, self.client_id = timeout, poll_interval, client_id
        self.progress_callback = progress_callback
        self.output_dir = Path(output_dir).expanduser() if output_dir is not None else None
        if timeout <= 0 or poll_interval <= 0:
            raise ValueError("timeout and poll_interval must be positive")

    def _request(self, path: str, payload: dict[str, Any] | None = None) -> Any:
        url = self.server + path
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data is not None else {})
        try:
            with urllib.request.urlopen(req, timeout=min(self.timeout, 30)) as response:
                raw = response.read()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ComfyUIError(f"Cannot reach ComfyUI at {self.server}: {exc}") from exc
        try:
            return json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ComfyUIError(f"ComfyUI returned invalid JSON for {path}") from exc

    def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        request.validate()
        workflow = build_comfyui_workflow(request, self.checkpoint, self.steps, self.cfg, self.sampler, self.scheduler)
        submitted = self._request("/prompt", {"prompt": workflow, "client_id": self.client_id})
        prompt_id = submitted.get("prompt_id")
        if not prompt_id:
            details = submitted.get("error") or submitted.get("node_errors") or submitted
            raise ComfyUIError(f"ComfyUI did not return a prompt_id: {details}")
        if self.progress_callback:
            self.progress_callback({"stage": "queued", "prompt_id": str(prompt_id), "message": "ComfyUI accepted the image job."})
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            history = self._request("/history/" + urllib.parse.quote(str(prompt_id), safe=""))
            record = history.get(str(prompt_id), {})
            if self.progress_callback:
                status = record.get("status", {})
                self.progress_callback({"stage": "processing", "prompt_id": str(prompt_id),
                    "comfyui_status": status.get("status_str", "running"),
                    "message": "ComfyUI is processing the image job."})
            for node_output in record.get("outputs", {}).values():
                for image in node_output.get("images", []):
                    filename = image.get("filename")
                    if filename:
                        query = urllib.parse.urlencode({"filename": filename, "subfolder": image.get("subfolder", ""),
                                                        "type": image.get("type", "output")})
                        output_uri = f"{self.server}/view?{query}"
                        output_path = None
                        if self.output_dir is not None:
                            self.output_dir.mkdir(parents=True, exist_ok=True)
                            safe_asset = re.sub(r"[^a-zA-Z0-9._-]+", "-", request.asset_id).strip(".-") or "image"
                            suffix = Path(filename).suffix.lower()
                            if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
                                suffix = ".png"
                            destination = self.output_dir / f"{safe_asset}{suffix}"
                            try:
                                with urllib.request.urlopen(output_uri, timeout=min(self.timeout, 30)) as response:
                                    payload = response.read()
                            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                                raise ComfyUIError(f"Image download failed after generation: {exc}") from exc
                            if not payload:
                                raise ComfyUIError("ComfyUI returned an empty image file.")
                            destination.write_bytes(payload)
                            output_path = str(destination.resolve())
                        return ImageGenerationResult(job_id=request.job_id, backend=self.name, status="succeeded",
                            output_uri=output_uri, output_path=output_path, model_name=self.checkpoint,
                            message=f"ComfyUI completed prompt {prompt_id}; image metadata returned.")
            time.sleep(self.poll_interval)
        raise ComfyUIError(f"Timed out waiting for ComfyUI prompt {prompt_id} after {self.timeout:g} seconds")
