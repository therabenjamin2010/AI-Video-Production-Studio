"""Stable interface for image-generation backends."""
from __future__ import annotations
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath
from typing import Any, Protocol

@dataclass(frozen=True)
class ImageGenerationRequest:
    job_id: str
    project_id: str
    asset_id: str
    subject_type: str
    subject_id: str
    prompt: str
    negative_prompt: str = ""
    width: int = 1024
    height: int = 1024
    seed: int | None = None
    reference_asset_ids: tuple[str, ...] = ()
    reference_image_filename: str | None = None
    reference_strength: float = 0.65
    lora_name: str | None = None
    lora_model_strength: float = 1.0
    lora_clip_strength: float = 1.0
    consistency_profile_id: str | None = None

    def validate(self) -> None:
        for name in ("job_id", "project_id", "asset_id", "subject_type", "subject_id", "prompt"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if self.width < 64 or self.height < 64 or self.width > 4096 or self.height > 4096:
            raise ValueError("width and height must be between 64 and 4096 pixels")
        if self.seed is not None and self.seed < 0:
            raise ValueError("seed cannot be negative")
        if not 0.0 <= self.reference_strength <= 1.0:
            raise ValueError("reference_strength must be between 0 and 1")
        if not 0.0 <= self.lora_model_strength <= 2.0 or not 0.0 <= self.lora_clip_strength <= 2.0:
            raise ValueError("LoRA strengths must be between 0 and 2")
        if self.reference_image_filename:
            name = self.reference_image_filename
            if PurePosixPath(name).name != name or "/" in name or "\\" in name:
                raise ValueError("reference_image_filename must be a filename in ComfyUI's input folder")
        if self.lora_name and (PurePosixPath(self.lora_name).is_absolute() or ".." in PurePosixPath(self.lora_name).parts):
            raise ValueError("lora_name must be a safe relative filename under ComfyUI's loras folder")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["reference_asset_ids"] = list(self.reference_asset_ids)
        return data

@dataclass(frozen=True)
class ImageGenerationResult:
    job_id: str
    backend: str
    status: str
    output_uri: str | None = None
    output_path: str | None = None
    model_name: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

class ImageGenerationAdapter(Protocol):
    name: str
    def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        """Generate one image or return a clear failure result."""
        ...
