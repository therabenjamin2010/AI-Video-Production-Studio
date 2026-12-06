"""Optional local image-embedding comparison against approved visual references.

Similarity is a triage signal, not proof of identity or exact continuity.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
from typing import Any, Protocol

class ImageEmbedder(Protocol):
    name: str
    def embed(self, image_path: Path) -> list[float]: ...

class OpenCLIPImageEmbedder:
    """Lazy-loaded OpenCLIP adapter; model weights are never downloaded implicitly here."""
    name = "open_clip_local"

    def __init__(self, model_name: str, checkpoint: str | Path, device: str = "cpu"):
        try:
            import open_clip
            import torch
        except ImportError as exc:
            raise RuntimeError("Install open_clip_torch and torch to use this adapter.") from exc
        self.torch = torch
        self.model, _, self.preprocess = open_clip.create_model_and_transforms(
            model_name, pretrained=None
        )
        checkpoint_path = Path(checkpoint)
        if not checkpoint_path.is_file():
            raise FileNotFoundError(f"local OpenCLIP checkpoint not found: {checkpoint_path}")
        try:
            state = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
        except TypeError:
            state = torch.load(checkpoint_path, map_location="cpu")
        if isinstance(state, dict) and "state_dict" in state:
            state = state["state_dict"]
        if isinstance(state, dict) and "model" in state and isinstance(state["model"], dict):
            state = state["model"]
        if not isinstance(state, dict):
            raise ValueError("checkpoint must contain a model state dictionary")
        self.model.load_state_dict(state, strict=True)
        self.model.eval().to(device)
        self.device = device

    def embed(self, image_path: Path) -> list[float]:
        from PIL import Image
        with Image.open(image_path) as image:
            tensor = self.preprocess(image.convert("RGB")).unsqueeze(0).to(self.device)
        with self.torch.no_grad():
            vector = self.model.encode_image(tensor).float()
            vector = vector / vector.norm(dim=-1, keepdim=True).clamp(min=1e-12)
        return vector[0].cpu().tolist()

def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        raise ValueError("embedding vectors must be non-empty and have equal dimensions")
    dot = sum(a*b for a,b in zip(left,right))
    norm_left = math.sqrt(sum(a*a for a in left))
    norm_right = math.sqrt(sum(b*b for b in right))
    if norm_left == 0 or norm_right == 0:
        raise ValueError("embedding vectors must have non-zero magnitude")
    return max(-1.0, min(1.0, dot/(norm_left*norm_right)))

def compare_visual_assets(document: dict[str, Any], embedder: ImageEmbedder,
                          base_dir: str | Path = ".", threshold: float = 0.72) -> dict[str, Any]:
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")
    references = document.get("references")
    candidates = document.get("candidates")
    if not isinstance(references, list) or not isinstance(candidates, list):
        raise ValueError("input must contain references and candidates lists")
    root = Path(base_dir)
    reference_vectors: dict[tuple[str, str], list[tuple[str, list[float]]]] = {}
    reference_records = []
    for item in references:
        if not isinstance(item, dict) or not all(item.get(k) for k in ("asset_id","subject_id","category","path")):
            raise ValueError("each reference needs asset_id, subject_id, category and path")
        path = Path(item["path"])
        if not path.is_absolute(): path = root / path
        if not path.is_file(): raise ValueError(f"reference image not found: {path}")
        vector = embedder.embed(path)
        key = (str(item["subject_id"]), str(item["category"]))
        reference_vectors.setdefault(key, []).append((str(item["asset_id"]), vector))
        reference_records.append({"asset_id":item["asset_id"],"subject_id":item["subject_id"],"category":item["category"]})
    results = []
    for item in candidates:
        if not isinstance(item, dict) or not all(item.get(k) for k in ("asset_id","subject_id","category","path")):
            raise ValueError("each candidate needs asset_id, subject_id, category and path")
        path = Path(item["path"])
        if not path.is_absolute(): path = root / path
        if not path.is_file():
            results.append({"asset_id":item["asset_id"],"status":"not_compared",
                            "reason":"candidate_image_missing"})
            continue
        key = (str(item["subject_id"]), str(item["category"]))
        refs = reference_vectors.get(key, [])
        if not refs:
            results.append({"asset_id":item["asset_id"],"status":"not_compared",
                            "reason":"no_matching_approved_reference",
                            "subject_id":item["subject_id"],"category":item["category"]})
            continue
        candidate_vector = embedder.embed(path)
        comparisons = [{"reference_asset_id":ref_id,
                        "similarity":round(cosine_similarity(candidate_vector, vector), 5)}
                       for ref_id, vector in refs]
        best = max(comparisons, key=lambda x:x["similarity"])
        results.append({"asset_id":item["asset_id"],"subject_id":item["subject_id"],
                        "category":item["category"],"status":"pass" if best["similarity"] >= threshold else "review",
                        "best_reference_asset_id":best["reference_asset_id"],
                        "best_similarity":best["similarity"],"threshold":threshold,
                        "comparisons":comparisons})
    compared = [x for x in results if x["status"] in ("pass","review")]
    return {"schema_version":"1.0.0","engine":"local_image_embedding_similarity",
            "embedder":embedder.name,"semantic_visual_analysis_performed":True,
            "identity_verification_performed":False,
            "summary":{"candidate_count":len(results),"compared_count":len(compared),
                       "pass_count":sum(x["status"]=="pass" for x in results),
                       "review_count":sum(x["status"]=="review" for x in results),
                       "not_compared_count":sum(x["status"]=="not_compared" for x in results)},
            "references":reference_records,"results":results,
            "interpretation":"Cosine similarity measures broad image-feature similarity. It is not calibrated proof of character identity, wardrobe continuity, or correct props."}

def main() -> None:
    parser=argparse.ArgumentParser(description="Compare generated images with approved local visual references.")
    parser.add_argument("input",type=Path,help="JSON with references and candidates arrays")
    parser.add_argument("--base-dir",type=Path,default=Path("."))
    parser.add_argument("--model",default="ViT-B-32")
    parser.add_argument("--checkpoint",required=True,type=Path,help="Path to an explicitly obtained local OpenCLIP state-dict checkpoint")
    parser.add_argument("--device",default="cpu")
    parser.add_argument("--threshold",type=float,default=0.72)
    parser.add_argument("--output",type=Path,default=Path("build/semantic_visual_report.json"))
    args=parser.parse_args()
    document=json.loads(args.input.read_text(encoding="utf-8"))
    embedder=OpenCLIPImageEmbedder(args.model,args.checkpoint,args.device)
    report=compare_visual_assets(document,embedder,args.base_dir,args.threshold)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"Compared {report['summary']['compared_count']}/{report['summary']['candidate_count']} images; "
          f"{report['summary']['review_count']} flagged for review.")

if __name__=="__main__":
    main()
