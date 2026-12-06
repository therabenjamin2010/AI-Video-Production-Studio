"""Local face detection and reference-matching interfaces.

YuNet detects face locations; it does not identify people. Identity matching requires
an explicitly supplied local face-embedding model through FaceEmbedder.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any, Protocol


class FaceDetector(Protocol):
    name: str
    def detect(self, image_path: Path) -> list[dict[str, Any]]: ...


class FaceEmbedder(Protocol):
    name: str
    def embed_face(self, image_path: Path, bbox: list[float]) -> list[float]: ...


class OpenCVYuNetDetector:
    """Optional OpenCV YuNet face detector using an explicit local ONNX file."""
    name = "opencv_yunet_local"

    def __init__(self, model_path: str | Path, score_threshold: float = 0.8,
                 nms_threshold: float = 0.3, top_k: int = 5000):
        try:
            import cv2
        except ImportError as exc:
            raise RuntimeError("Install opencv-contrib-python to use YuNet.") from exc
        self.cv2 = cv2
        path = Path(model_path)
        if not path.is_file():
            raise FileNotFoundError(f"YuNet ONNX model not found: {path}")
        self.model_path = path
        self.score_threshold = score_threshold
        self.nms_threshold = nms_threshold
        self.top_k = top_k

    def detect(self, image_path: Path) -> list[dict[str, Any]]:
        image = self.cv2.imread(str(image_path))
        if image is None:
            raise ValueError(f"could not read image: {image_path}")
        height, width = image.shape[:2]
        detector = self.cv2.FaceDetectorYN.create(
            str(self.model_path), "", (width, height), self.score_threshold,
            self.nms_threshold, self.top_k
        )
        _, faces = detector.detect(image)
        results = []
        if faces is not None:
            for face in faces:
                x, y, w, h = map(float, face[:4])
                results.append({"bbox": [x, y, x + w, y + h],
                                "detector_confidence": float(face[-1])})
        return results


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        raise ValueError("embedding vectors must be non-empty and have equal dimensions")
    dot = sum(a * b for a, b in zip(left, right))
    nl = math.sqrt(sum(a * a for a in left))
    nr = math.sqrt(sum(b * b for b in right))
    if nl == 0 or nr == 0:
        raise ValueError("embedding vectors must have non-zero magnitude")
    return max(-1.0, min(1.0, dot / (nl * nr)))


def _validate_face(face: dict[str, Any]) -> list[float]:
    bbox = face.get("bbox")
    if not isinstance(bbox, list) or len(bbox) != 4:
        raise ValueError("face detector must return bbox [x1,y1,x2,y2]")
    box = list(map(float, bbox))
    if box[2] <= box[0] or box[3] <= box[1]:
        raise ValueError("face bounding box must have positive width and height")
    return box


def match_character_faces(document: dict[str, Any], detector: FaceDetector,
                          embedder: FaceEmbedder, base_dir: str | Path = ".",
                          threshold: float = 0.55, ambiguity_margin: float = 0.05
                          ) -> dict[str, Any]:
    """Match detected faces to approved character portrait references.

    A match is accepted only above threshold and sufficiently separated from the
    second-best character. Scores are model-specific and must be calibrated.
    """
    if not 0 <= threshold <= 1 or not 0 <= ambiguity_margin <= 1:
        raise ValueError("threshold and ambiguity_margin must be between 0 and 1")
    references = document.get("references")
    frames = document.get("frames")
    if not isinstance(references, list) or not references or not isinstance(frames, list):
        raise ValueError("input requires non-empty references and a frames list")
    root = Path(base_dir)
    reference_vectors: dict[str, list[list[float]]] = {}
    reference_assets = []
    for item in references:
        if not isinstance(item, dict) or not item.get("character_id") or not item.get("path"):
            raise ValueError("each reference needs character_id and path")
        path = Path(item["path"])
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            raise FileNotFoundError(f"reference image not found: {path}")
        faces = detector.detect(path)
        if not faces:
            raise ValueError(f"no face detected in approved reference: {path}")
        face = max(faces, key=lambda x: float(x.get("detector_confidence", 0)))
        vector = embedder.embed_face(path, _validate_face(face))
        reference_vectors.setdefault(str(item["character_id"]), []).append(vector)
        reference_assets.append({"character_id": str(item["character_id"]),
                                 "path": str(item["path"])})
    results = []
    for frame in frames:
        if not isinstance(frame, dict) or not frame.get("path"):
            raise ValueError("each frame needs timestamp_seconds and path")
        path = Path(frame["path"])
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            results.append({"timestamp_seconds": float(frame.get("timestamp_seconds", 0)),
                            "path": str(frame["path"]), "status": "not_compared",
                            "reason": "frame_missing"})
            continue
        detected = detector.detect(path)
        face_results = []
        for index, face in enumerate(detected):
            bbox = _validate_face(face)
            vector = embedder.embed_face(path, bbox)
            scores = []
            for character_id, vectors in reference_vectors.items():
                score = max(cosine_similarity(vector, ref) for ref in vectors)
                scores.append({"character_id": character_id, "similarity": round(score, 5)})
            scores.sort(key=lambda x: x["similarity"], reverse=True)
            best = scores[0] if scores else None
            margin = (best["similarity"] - scores[1]["similarity"]) if len(scores) > 1 else 1.0
            accepted = bool(best and best["similarity"] >= threshold and margin >= ambiguity_margin)
            status = "matched" if accepted else ("ambiguous" if best and best["similarity"] >= threshold else "unrecognized")
            face_results.append({"face_index": index, "bbox": bbox, "status": status,
                "character_id": best["character_id"] if accepted else None,
                "best_similarity": best["similarity"] if best else None,
                "best_to_second_margin": round(margin, 5) if best else None,
                "comparisons": scores})
        results.append({"timestamp_seconds": float(frame["timestamp_seconds"]),
                        "path": str(frame["path"]), "face_count": len(face_results),
                        "faces": face_results,
                        "status": "review" if any(x["status"] != "matched" for x in face_results)
                                  else ("pass" if face_results else "not_compared")})
    matched = sum(face["status"] == "matched" for result in results for face in result.get("faces", []))
    unresolved = sum(face["status"] != "matched" for result in results for face in result.get("faces", []))
    return {"schema_version": "1.0.0", "engine": "local_face_reference_matching",
        "detector": detector.name, "embedder": embedder.name,
        "identity_recognition_performed": True,
        "summary": {"frame_count": len(results), "matched_face_count": matched,
                    "unresolved_face_count": unresolved},
        "references": reference_assets, "results": results,
        "interpretation": "Model similarity is a candidate identity signal, not proof. Review false matches, occlusion, pose, lighting and threshold calibration before approval.",
        "limitations": ["YuNet supplies face boxes only; identity comes from the separately configured embedder.",
            "No pretrained weights are downloaded or bundled.",
            "Thresholds are model- and domain-specific and require calibration on approved data.",
            "Performance depends on local hardware; human review is required."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Match local video-frame faces to approved character portraits.")
    parser.add_argument("input", type=Path)
    parser.add_argument("--yunet-model", required=True, type=Path)
    parser.add_argument("--embedder-module", required=True,
                        help="Python module implementing create_embedder() returning FaceEmbedder")
    parser.add_argument("--threshold", type=float, default=0.55)
    parser.add_argument("--ambiguity-margin", type=float, default=0.05)
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, default=Path("build/face_identity_report.json"))
    args = parser.parse_args()
    import importlib
    module = importlib.import_module(args.embedder_module)
    detector = OpenCVYuNetDetector(args.yunet_model)
    embedder = module.create_embedder()
    report = match_character_faces(json.loads(args.input.read_text(encoding="utf-8")),
        detector, embedder, args.base_dir, args.threshold, args.ambiguity_margin)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Matched {report['summary']['matched_face_count']} faces; "
          f"{report['summary']['unresolved_face_count']} need review.")


if __name__ == "__main__":
    main()
