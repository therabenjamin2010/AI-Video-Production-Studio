"""Face-region appearance consistency checks using an explicitly supplied local adapter.

This module does not ship a detector, download model weights, or identify real people.
It compares adapter-provided face-region embeddings for fictional/creative character
assets against approved references. Scores are review signals, never identity proof.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Protocol

from quality.semantic_consistency import cosine_similarity


class FaceFeatureProvider(Protocol):
    """Adapter contract for a local face detector plus face-region feature extractor."""
    name: str

    def analyze(self, image_path: Path) -> list[dict[str, Any]]:
        """Return face regions with bbox, embedding and optional detection confidence."""
        ...


def _validate_face(face: dict[str, Any]) -> None:
    if not isinstance(face, dict) or not isinstance(face.get("embedding"), list):
        raise ValueError("each detected face needs an embedding list")
    if not face["embedding"] or any(not isinstance(x, (int, float)) for x in face["embedding"]):
        raise ValueError("face embedding must contain numeric values")
    bbox = face.get("bbox")
    if bbox is not None and (not isinstance(bbox, list) or len(bbox) != 4):
        raise ValueError("bbox must be [x1, y1, x2, y2] when provided")
    confidence = face.get("confidence")
    if confidence is not None and not 0 <= float(confidence) <= 1:
        raise ValueError("face detection confidence must be between 0 and 1")


def compare_face_appearance(document: dict[str, Any], provider: FaceFeatureProvider,
                            base_dir: str | Path = ".", threshold: float = 0.68,
                            min_detection_confidence: float = 0.0) -> dict[str, Any]:
    """Compare candidate face regions with approved references grouped by subject_id."""
    if not 0 <= threshold <= 1 or not 0 <= min_detection_confidence <= 1:
        raise ValueError("threshold and min_detection_confidence must be between 0 and 1")
    references, candidates = document.get("references"), document.get("candidates")
    if not isinstance(references, list) or not isinstance(candidates, list):
        raise ValueError("input must contain references and candidates lists")
    root = Path(base_dir)
    reference_vectors: dict[str, list[tuple[str, list[float]]]] = {}
    reference_records = []
    for item in references:
        if not isinstance(item, dict) or not all(item.get(k) for k in ("asset_id", "subject_id", "path")):
            raise ValueError("each approved reference needs asset_id, subject_id and path")
        path = Path(item["path"])
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            raise FileNotFoundError(f"approved face reference not found: {path}")
        faces = provider.analyze(path)
        if not isinstance(faces, list) or not faces:
            raise ValueError(f"no face region detected in approved reference: {path}")
        for face in faces:
            _validate_face(face)
        # Preserve every approved face crop as a possible appearance reference.
        for index, face in enumerate(faces):
            reference_vectors.setdefault(str(item["subject_id"]), []).append(
                (f"{item['asset_id']}#face-{index + 1}", face["embedding"]))
        reference_records.append({"asset_id": item["asset_id"],
                                  "subject_id": item["subject_id"],
                                  "face_count": len(faces)})

    results = []
    for item in candidates:
        if not isinstance(item, dict) or not all(item.get(k) for k in ("asset_id", "subject_id", "path")):
            raise ValueError("each candidate needs asset_id, subject_id and path")
        path = Path(item["path"])
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            results.append({"asset_id": item["asset_id"], "status": "not_compared",
                            "reason": "candidate_image_missing"})
            continue
        refs = reference_vectors.get(str(item["subject_id"]), [])
        if not refs:
            results.append({"asset_id": item["asset_id"], "status": "not_compared",
                            "reason": "no_approved_face_reference"})
            continue
        faces = provider.analyze(path)
        if not isinstance(faces, list):
            raise ValueError("face provider must return a list")
        for face in faces:
            _validate_face(face)
        accepted = [face for face in faces
                    if float(face.get("confidence", 1.0)) >= min_detection_confidence]
        if not accepted:
            results.append({"asset_id": item["asset_id"], "subject_id": item["subject_id"],
                            "status": "review", "reason": "no_confident_face_detected",
                            "detected_face_count": len(faces)})
            continue
        face_results = []
        for index, face in enumerate(accepted):
            scores = [{"reference_face_id": ref_id,
                       "similarity": round(cosine_similarity(face["embedding"], vector), 5)}
                      for ref_id, vector in refs]
            best = max(scores, key=lambda value: value["similarity"])
            face_results.append({"face_index": index + 1, "bbox": face.get("bbox"),
                                 "detection_confidence": face.get("confidence"),
                                 "best_reference_face_id": best["reference_face_id"],
                                 "similarity": best["similarity"],
                                 "status": "pass" if best["similarity"] >= threshold else "review"})
        # Multiple faces are not silently treated as a single-character match.
        all_match = len(accepted) == 1 and all(x["status"] == "pass" for x in face_results)
        results.append({"asset_id": item["asset_id"], "subject_id": item["subject_id"],
                        "status": "pass" if all_match else "review",
                        "reason": "multiple_faces_detected" if len(accepted) > 1 else None,
                        "detected_face_count": len(faces), "compared_face_count": len(accepted),
                        "faces": face_results, "threshold": threshold})

    return {"schema_version": "1.0.0", "engine": "local_face_region_appearance_similarity",
            "provider": provider.name, "face_appearance_comparison_performed": True,
            "real_person_identity_recognition_performed": False,
            "summary": {"candidate_count": len(results),
                        "pass_count": sum(x["status"] == "pass" for x in results),
                        "review_count": sum(x["status"] == "review" for x in results),
                        "not_compared_count": sum(x["status"] == "not_compared" for x in results)},
            "references": reference_records, "results": results,
            "interpretation": "Embedding similarity is an assistive face-appearance signal. It can vary with pose, lighting, expression, occlusion and model choice; it does not establish identity. Human review is mandatory."}


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare generated character face appearance with approved local references.")
    parser.add_argument("input", type=Path, help="JSON with references and candidates arrays")
    parser.add_argument("--provider", required=True,
                        help="A provider must be integrated by the application; no default model is bundled.")
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    parser.add_argument("--threshold", type=float, default=0.68)
    parser.add_argument("--min-detection-confidence", type=float, default=0.0)
    parser.add_argument("--output", type=Path, default=Path("build/face_consistency_report.json"))
    args = parser.parse_args()
    raise SystemExit("No built-in face model is bundled. Use compare_face_appearance() with an explicitly configured local FaceFeatureProvider.")


if __ not in ("__main__",):
    pass
if __name__ == "__main__":
    main()
