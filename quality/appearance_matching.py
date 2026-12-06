"""Human-in-the-loop appearance candidate ranking for recurring film entities.

The embedder is an injected local adapter. Similarity ranks candidates only;
it never assigns an identity or proves that two detections are the same person.
"""
from __future__ import annotations
import math
from pathlib import Path
from typing import Any, Protocol


class AppearanceEmbedder(Protocol):
    name: str
    def embed(self, image_path: Path, bbox: list[float] | None = None) -> list[float]: ...


class OpenCLIPAppearanceEmbedder:
    """Optional local OpenCLIP crop embedder; broad similarity, not person ReID."""
    name = "open_clip_local_crop"

    def __init__(self, model_name: str, checkpoint: str | Path, device: str = "cpu"):
        checkpoint_path = Path(checkpoint)
        if not checkpoint_path.is_file():
            raise FileNotFoundError(f"local OpenCLIP checkpoint not found: {checkpoint_path}")
        try:
            import open_clip
            import torch
        except ImportError as exc:
            raise RuntimeError("Install open_clip_torch and torch to use this adapter.") from exc
        self.torch = torch
        self.model, _, self.preprocess = open_clip.create_model_and_transforms(
            model_name, pretrained=None
        )
        try:
            state = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
        except TypeError:
            state = torch.load(checkpoint_path, map_location="cpu")
        if isinstance(state, dict) and "state_dict" in state:
            state = state["state_dict"]
        if isinstance(state, dict) and isinstance(state.get("model"), dict):
            state = state["model"]
        if not isinstance(state, dict):
            raise ValueError("checkpoint must contain a model state dictionary")
        self.model.load_state_dict(state, strict=True)
        self.model.eval().to(device)
        self.device = device

    def embed(self, image_path: Path, bbox: list[float] | None = None) -> list[float]:
        from PIL import Image
        with Image.open(image_path) as source:
            image = source.convert("RGB")
            if bbox is not None:
                if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
                    raise ValueError("bbox must contain [x1, y1, x2, y2]")
                width, height = image.size
                x1, y1, x2, y2 = (float(v) for v in bbox)
                x1, x2 = max(0, min(width, x1)), max(0, min(width, x2))
                y1, y2 = max(0, min(height, y1)), max(0, min(height, y2))
                if x2 <= x1 or y2 <= y1:
                    raise ValueError("bbox must describe a non-empty crop inside the image")
                image = image.crop((int(x1), int(y1), int(x2), int(y2)))
            tensor = self.preprocess(image).unsqueeze(0).to(self.device)
        with self.torch.no_grad():
            vector = self.model.encode_image(tensor).float()
            vector = vector / vector.norm(dim=-1, keepdim=True).clamp(min=1e-12)
        return vector[0].cpu().tolist()


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        raise ValueError("embeddings must be non-empty and have equal dimensions")
    if any(not math.isfinite(float(x)) for x in left + right):
        raise ValueError("embeddings must contain finite numbers")
    dot = sum(float(a) * float(b) for a, b in zip(left, right))
    norm_left = math.sqrt(sum(float(x) ** 2 for x in left))
    norm_right = math.sqrt(sum(float(x) ** 2 for x in right))
    if norm_left == 0 or norm_right == 0:
        raise ValueError("zero-length embeddings cannot be compared")
    return dot / (norm_left * norm_right)


def rank_appearance_candidates(detections: list[dict[str, Any]],
                               reference_gallery: list[dict[str, Any]],
                               embedder: AppearanceEmbedder,
                               base_dir: str | Path = ".",
                               min_similarity: float = 0.55,
                               min_margin: float = 0.05) -> dict[str, Any]:
    """Rank gallery entity candidates for each detection; require human approval."""
    if not 0 <= min_similarity <= 1 or not 0 <= min_margin <= 2:
        raise ValueError("similarity threshold must be 0..1 and margin 0..2")
    if not isinstance(detections, list) or not isinstance(reference_gallery, list):
        raise ValueError("detections and reference_gallery must be lists")
    root = Path(base_dir)
    gallery = []
    seen = set()
    for item in reference_gallery:
        if not isinstance(item, dict):
            raise ValueError("each gallery item must be an object")
        entity_id = str(item.get("entity_id", "")).strip()
        image_path = str(item.get("image_path", "")).strip()
        if not entity_id or not image_path:
            raise ValueError("gallery items need entity_id and image_path")
        if entity_id in seen:
            raise ValueError(f"duplicate gallery entity_id: {entity_id}")
        seen.add(entity_id)
        path = Path(image_path)
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            raise FileNotFoundError(f"reference image not found: {path}")
        gallery.append((entity_id, path, item.get("bbox")))

    reference_vectors = [(entity_id, embedder.embed(path, bbox)) for entity_id, path, bbox in gallery]
    results = []
    for detection in detections:
        if not isinstance(detection, dict):
            raise ValueError("each detection must be an object")
        detection_id = str(detection.get("detection_id", "")).strip()
        image_path = str(detection.get("image_path", "")).strip()
        if not detection_id or not image_path:
            raise ValueError("each detection needs detection_id and image_path")
        path = Path(image_path)
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            raise FileNotFoundError(f"detection image not found: {path}")
        vector = embedder.embed(path, detection.get("bbox"))
        ranked = sorted(
            [{"entity_id": entity_id,
              "similarity": round(cosine_similarity(vector, reference), 6)}
             for entity_id, reference in reference_vectors],
            key=lambda x: x["similarity"], reverse=True
        )
        best = ranked[0] if ranked else None
        second = ranked[1] if len(ranked) > 1 else None
        margin = (best["similarity"] - second["similarity"]) if best and second else (
            best["similarity"] if best else None)
        confident_candidate = bool(best and best["similarity"] >= min_similarity
                                   and margin is not None and margin >= min_margin)
        results.append({
            "detection_id": detection_id,
            "shot_id": detection.get("shot_id"),
            "asset_id": detection.get("asset_id"),
            "frame_id": detection.get("frame_id"),
            "ranked_candidates": ranked,
            "top_candidate_entity_id": best["entity_id"] if best else None,
            "top_similarity": best["similarity"] if best else None,
            "top_margin": round(margin, 6) if margin is not None else None,
            "candidate_strength": "clear_candidate" if confident_candidate else "ambiguous_or_weak",
            "assignment_status": "human_review_required",
            "approved_entity_id": None
        })
    return {
        "schema_version": "1.0.0",
        "engine": "local_appearance_candidate_ranker",
        "embedder": embedder.name,
        "model_inference_performed": True,
        "identity_assignment_performed": False,
        "summary": {"detection_count": len(results),
                    "clear_candidate_count": sum(x["candidate_strength"] == "clear_candidate" for x in results),
                    "ambiguous_or_weak_count": sum(x["candidate_strength"] == "ambiguous_or_weak" for x in results)},
        "results": results,
        "limitations": [
            "Similarity scores are model-dependent ranking signals, not identity probabilities.",
            "Every candidate requires explicit human approval before it can become a screenplay entity observation.",
            "Lighting, pose, occlusion, costume changes, camera angle and image quality can distort similarity.",
            "No embedder or model weights are bundled; supply a legally obtained local adapter and checkpoint."
        ]
    }
