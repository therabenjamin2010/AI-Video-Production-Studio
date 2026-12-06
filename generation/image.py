"""Stable interface for image-generation backends."""
from __future__ import annotations
from dataclasses import asdict, dataclass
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

    def validate(self) -> None:
        for name in ("job_id", "project_id", "asset_id", "subject_type", "subject_id", "prompt"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if self.width < 64 or self.height < 64 or self.width > 4096 or self.height > 4096:
            raise ValueError("width and height must be between 64 and 4096 pixels")
        if self.seed is not None and self.seed < 0:
            raise ValueError("seed cannot be negative")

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
    model_name: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

class ImageGenerationAdapter(Protocol):
    name: str
    def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        """Generate one image or return a clear failure result."""
        ...
