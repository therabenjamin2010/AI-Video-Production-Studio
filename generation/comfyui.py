"""ComfyUI HTTP adapter for local/open-source image generation."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from generation.image import ImageGenerationRequest, ImageGenerationResult


class ComfyUIError(RuntimeError):
    """Raised when ComfyUI cannot accept or complete a generation request."""


def build_comfyui_workflow(request: ImageGenerationRequest, checkpoint: str,
                           steps: int = 24, cfg: float = 7.0,
                           sampler: str = "euler", scheduler: str = "normal") -> dict[str, Any]:
    """Build a basic checkpoint-based ComfyUI txt2img workflow."""
    request.validate()
    if not checkpoint.strip():
        raise ValueError("checkpoint must be a non-empty model filename")
    if steps < 1 or steps > 150:
        raise ValueError("steps must be between 1 and 150")
    if cfg <= 0 or cfg > 30:
        raise ValueError("cfg must be greater than 0 and at most 30")
    seed = request.seed if request.seed is not None else int(time.time_ns() % (2**31))
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": request.prompt, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": request.negative_prompt, "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": request.width, "height": request.height, "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {
            "seed": seed, "steps": steps, "cfg": cfg, "sampler_name": sampler,
            "scheduler": scheduler, "denoise": 1.0, "model": ["1", 0],
            "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0]}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"filename_prefix": f"ai_video_studio/{request.asset_id}", "images": ["6", 0]}},
    }


class ComfyUIImageAdapter:
    """Submit a workflow to ComfyUI and wait for its generated image metadata."""

    name = "comfyui"

    def __init__(self, server: str = "http://127.0.0.1:8188", checkpoint: str = "",
                 steps: int = 24, cfg: float = 7.0, sampler: str = "euler",
                 scheduler: str = "normal", timeout: float = 600,
                 poll_interval: float = 2.0, client_id: str = "ai-video-production-studio"):
        self.server = server.rstrip("/")
        self.checkpoint = checkpoint
        self.steps = steps
        self.cfg = cfg
        self.sampler = sampler
        self.scheduler = scheduler
        self.timeout = timeout
        self.poll_interval = poll_interval
        self.client_id = client_id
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
        workflow = build_comfyui_workflow(request, self.checkpoint, self.steps,
                                          self.cfg, self.sampler, self.scheduler)
        submitted = self._request("/prompt", {"prompt": workflow, "client_id": self.client_id})
        prompt_id = submitted.get("prompt_id")
        if not prompt_id:
            details = submitted.get("error") or submitted.get("node_errors") or submitted
            raise ComfyUIError(f"ComfyUI did not return a prompt_id: {details}")
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            history = self._request("/history/" + urllib.parse.quote(str(prompt_id), safe=""))
            record = history.get(str(prompt_id), {})
            outputs = record.get("outputs", {})
            for node_output in outputs.values():
                for image in node_output.get("images", []):
                    filename = image.get("filename")
                    if filename:
                        query = urllib.parse.urlencode({
                            "filename": filename,
                            "subfolder": image.get("subfolder", ""),
                            "type": image.get("type", "output"),
                        })
                        return ImageGenerationResult(
                            job_id=request.job_id, backend=self.name, status="succeeded",
                            output_uri=f"{self.server}/view?{query}",
                            model_name=self.checkpoint,
                            message=f"ComfyUI completed prompt {prompt_id}; image metadata returned.",
                        )
            if record.get("status", {}).get("status_str") == "error":
                raise ComfyUIError(f"ComfyUI generation failed for prompt {prompt_id}: {record.get('status')}")
            time.sleep(self.poll_interval)
        raise ComfyUIError(f"Timed out waiting for ComfyUI prompt {prompt_id} after {self.timeout:g} seconds")
