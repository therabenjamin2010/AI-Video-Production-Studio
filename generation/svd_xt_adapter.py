"""Optional local-cache-only Stable Video Diffusion XT 1.1 adapter.

Uses the existing VideoGenerationAdapter request/result contract. It never
downloads model weights: the exact model revision must already be cached.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from generation.video import VideoGenerationError, VideoGenerationRequest, VideoGenerationResult


class StableVideoDiffusionXTAdapter:
    """Run the pilot-verified SVD XT image-to-video baseline with Diffusers."""

    name = "svd-xt-diffusers"
    MODEL_ID = "stabilityai/stable-video-diffusion-img2vid-xt-1-1"

    def __init__(self, output_dir: str | Path = "build/video", model_revision: str | None = None,
                 local_files_only: bool = True, progress_callback: Any | None = None):
        if local_files_only is not True:
            raise ValueError("SVD XT adapter is local-cache-only; model downloads are deliberately disabled")
        self.output_dir = Path(output_dir)
        self.model_revision = model_revision
        self.progress_callback = progress_callback
        self._pipeline = None

    def _load_pipeline(self):
        if self._pipeline is not None:
            return self._pipeline
        try:
            import torch
            from diffusers import StableVideoDiffusionPipeline
        except ImportError as exc:
            raise VideoGenerationError(
                "SVD XT requires the pilot-tested Diffusers, Transformers, Accelerate and PyTorch dependencies."
            ) from exc
        if not torch.cuda.is_available():
            raise VideoGenerationError("SVD XT requires an available CUDA GPU; CPU-only generation is not enabled.")
        kwargs = {"torch_dtype": torch.float16, "variant": "fp16", "local_files_only": True}
        if self.model_revision:
            kwargs["revision"] = self.model_revision
        try:
            pipe = StableVideoDiffusionPipeline.from_pretrained(self.MODEL_ID, **kwargs)
            pipe.enable_model_cpu_offload()
            pipe.unet.enable_forward_chunking()
        except Exception as exc:
            raise VideoGenerationError(
                "SVD XT weights are not available in the local Hugging Face cache or could not be loaded. "
                "No model download was attempted."
            ) from exc
        self._pipeline = pipe
        return pipe

    def generate(self, request: VideoGenerationRequest) -> VideoGenerationResult:
        request.validate()
        if request.quality_mode != "balanced":
            raise ValueError(
                "SVD XT Maximum Quality is not enabled: only the 20-step balanced pilot profile has been verified."
            )
        if (request.width, request.height, request.fps) != (1024, 576, 7) or abs(request.duration_seconds - (25 / 7)) > 0.01:
            raise ValueError("SVD XT requires its verified fixed profile: 1024×576, 25 frames, 7 FPS (3.57 seconds).")
        if not request.reference_image_path:
            raise ValueError("SVD XT is image-to-video only and requires reference_image_path.")
        image_path = Path(request.reference_image_path)
        if not image_path.is_file():
            raise ValueError("SVD XT reference image does not exist.")
        try:
            import torch
            from PIL import Image
            from diffusers.utils import export_to_video
        except ImportError as exc:
            raise VideoGenerationError("SVD XT image/video dependencies are not installed.") from exc

        self.output_dir.mkdir(parents=True, exist_ok=True)
        safe_id = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in request.shot_id)
        output_path = self.output_dir / f"{safe_id or 'shot'}-svd-xt.mp4"
        if self.progress_callback:
            self.progress_callback({"stage": "loading", "message": "Loading cached SVD XT weights."})
        pipe = self._load_pipeline()
        with Image.open(image_path) as source:
            image = source.convert("RGB").resize((1024, 576), Image.Resampling.LANCZOS)
        generator = torch.Generator(device="cpu").manual_seed(
            request.seed if request.seed is not None else 424242
        )
        try:
            result = pipe(
                image,
                num_frames=25,
                num_inference_steps=20,
                generator=generator,
                motion_bucket_id=127,
                noise_aug_strength=0.02,
                decode_chunk_size=1,
            )
            frames = result.frames[0]
            if len(frames) != 25:
                raise VideoGenerationError(f"SVD XT returned {len(frames)} frames; expected 25.")
            export_to_video(frames, str(output_path), fps=7)
        except VideoGenerationError:
            raise
        except Exception as exc:
            raise VideoGenerationError(f"SVD XT inference or video export failed: {exc}") from exc
        digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
        return VideoGenerationResult(
            job_id=request.job_id, backend=self.name, status="succeeded",
            output_uri=str(output_path), model_name=self.MODEL_ID,
            message=f"SVD XT produced 25 frames at 1024x576 / 7 fps; sha256={digest}.",
        )
