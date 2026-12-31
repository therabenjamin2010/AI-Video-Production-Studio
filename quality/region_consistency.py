"""Provider-agnostic wardrobe, hairstyle, prop and environment continuity checks.

A configured local adapter supplies region embeddings. No detector, segmentation model,
weights, or automatic downloads are bundled. Similarity is a review signal, not proof.
"""
from __future__ import annotations
from pathlib import Path
from typing import Any, Protocol
from quality.semantic_consistency import cosine_similarity


class RegionFeatureProvider(Protocol):
    name: str
    def analyze_region(self, image_path: Path, region_type: str,
                       entity_id: str) -> dict[str, Any] | None:
        """Return {embedding, bbox?, confidence?} for the requested region, or None."""
        ...


SUPPORTED_REGION_TYPES = {"face", "hairstyle", "wardrobe", "prop", "environment", "lighting"}


def compare_region_consistency(document: dict[str, Any], provider: RegionFeatureProvider,
                               base_dir: str | Path = ".", threshold: float = 0.72,
                               min_confidence: float = 0.0) -> dict[str, Any]:
    if not 0 <= threshold <= 1 or not 0 <= min_confidence <= 1:
        raise ValueError("threshold and min_confidence must be between 0 and 1")
    references, candidates = document.get("references"), document.get("candidates")
    if not isinstance(references, list) or not isinstance(candidates, list):
        raise ValueError("input must contain references and candidates lists")
    root = Path(base_dir)
    vectors: dict[tuple[str, str], list[tuple[str, list[float]]]] = {}
    reference_records = []
    for item in references:
        if not isinstance(item, dict) or not all(item.get(k) for k in ("asset_id", "entity_id", "region_type", "path")):
            raise ValueError("each reference needs asset_id, entity_id, region_type and path")
        if item["region_type"] not in SUPPORTED_REGION_TYPES:
            raise ValueError(f"unsupported region_type: {item['region_type']}")
        path = Path(item["path"])
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            raise FileNotFoundError(f"approved region reference not found: {path}")
        feature = provider.analyze_region(path, item["region_type"], str(item["entity_id"]))
        if not feature:
            raise ValueError(f"approved reference region not detected: {item['asset_id']}")
        embedding = feature.get("embedding")
        if not isinstance(embedding, list) or not embedding or any(not isinstance(x, (int, float)) for x in embedding):
            raise ValueError("region provider must return a non-empty numeric embedding")
        confidence = float(feature.get("confidence", 1.0))
        if not 0 <= confidence <= 1:
            raise ValueError("region confidence must be between 0 and 1")
        key = (str(item["entity_id"]), str(item["region_type"]))
        vectors.setdefault(key, []).append((str(item["asset_id"]), embedding))
        reference_records.append({"asset_id": item["asset_id"], "entity_id": item["entity_id"],
                                  "region_type": item["region_type"]})
    results = []
    for item in candidates:
        if not isinstance(item, dict) or not all(item.get(k) for k in ("asset_id", "entity_id", "region_type", "path")):
            raise ValueError("each candidate needs asset_id, entity_id, region_type and path")
        if item["region_type"] not in SUPPORTED_REGION_TYPES:
            raise ValueError(f"unsupported region_type: {item['region_type']}")
        path = Path(item["path"])
        if not path.is_absolute():
            path = root / path
        base = {"asset_id": item["asset_id"], "entity_id": item["entity_id"],
                "region_type": item["region_type"], "shot_id": item.get("shot_id")}
        refs = vectors.get((str(item["entity_id"]), str(item["region_type"])), [])
        if not refs:
            results.append({**base, "status": "not_compared", "reason": "no_approved_region_reference"})
            continue
        if not path.is_file():
            results.append({**base, "status": "not_compared", "reason": "candidate_image_missing"})
            continue
        feature = provider.analyze_region(path, item["region_type"], str(item["entity_id"]))
        if not feature:
            results.append({**base, "status": "review", "reason": "expected_region_not_detected"})
            continue
        confidence = float(feature.get("confidence", 1.0))
        embedding = feature.get("embedding")
        if not isinstance(embedding, list) or not embedding or any(not isinstance(x, (int, float)) for x in embedding):
            raise ValueError("region provider must return a non-empty numeric embedding")
        if confidence < min_confidence:
            results.append({**base, "status": "review", "reason": "region_detection_confidence_too_low",
                            "confidence": confidence})
            continue
        comparisons = [{"reference_asset_id": ref_id,
                        "similarity": round(cosine_similarity(embedding, vector), 5)}
                       for ref_id, vector in refs]
        best = max(comparisons, key=lambda x: x["similarity"])
        results.append({**base, "status": "pass" if best["similarity"] >= threshold else "review",
                        "best_reference_asset_id": best["reference_asset_id"],
                        "similarity": best["similarity"], "threshold": threshold,
                        "confidence": confidence, "bbox": feature.get("bbox"),
                        "reason": None if best["similarity"] >= threshold else "region_appearance_mismatch"})
    return {"schema_version": "1.0.0", "engine": "local_region_appearance_similarity",
            "provider": provider.name, "region_consistency_analysis_performed": True,
            "supported_region_types": sorted(SUPPORTED_REGION_TYPES),
            "summary": {"candidate_count": len(results),
                        "pass_count": sum(x["status"] == "pass" for x in results),
                        "review_count": sum(x["status"] == "review" for x in results),
                        "not_compared_count": sum(x["status"] == "not_compared" for x in results)},
            "references": reference_records, "results": results,
            "interpretation": "Region embeddings are assistive continuity signals. They do not prove exact wardrobe, hairstyle, prop or environment correctness; human review is mandatory."}


def main() -> None:
    import argparse
    import importlib
    import json

    parser = argparse.ArgumentParser(description="Compare approved face, wardrobe, hairstyle, prop and environment regions.")
    parser.add_argument("input", type=Path, help="JSON with approved references and candidate image regions")
    parser.add_argument("--provider-module", required=True, help="Local Python module implementing the configured region feature provider")
    parser.add_argument("--provider-factory", default="create_provider", help="Factory function in the provider module")
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    parser.add_argument("--threshold", type=float, default=0.72)
    parser.add_argument("--min-confidence", type=float, default=0.0)
    parser.add_argument("--output", type=Path, default=Path("build/region_consistency_report.json"))
    args = parser.parse_args()
    module = importlib.import_module(args.provider_module)
    factory = getattr(module, args.provider_factory, None)
    if not callable(factory):
        raise RuntimeError(f"provider factory {args.provider_factory!r} is not callable in {args.provider_module!r}")
    provider = factory()
    if not callable(getattr(provider, "analyze_region", None)) or not getattr(provider, "name", None):
        raise TypeError("region provider must expose name and analyze_region(image_path, region_type, entity_id)")
    document = json.loads(args.input.read_text(encoding="utf-8"))
    report = compare_region_consistency(document, provider, args.base_dir,
                                        args.threshold, args.min_confidence)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = report["summary"]
    print(f"Compared {summary['candidate_count']} regions: {summary['pass_count']} pass, "
          f"{summary['review_count']} review, {summary['not_compared_count']} not compared.")


if __name__ == "__main__":
    main()
