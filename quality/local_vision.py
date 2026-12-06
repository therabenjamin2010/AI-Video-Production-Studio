"""Optional local YOLO detector adapter for shot keyframes and sampled video frames.

Requires ultralytics and a user-supplied local model checkpoint. No weights are
downloaded automatically. Detection labels are object classes, NOT character IDs.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any, Protocol


class Detector(Protocol):
    name: str
    def detect(self, image_path: Path) -> list[dict[str, Any]]: ...


class UltralyticsYOLODetector:
    def __init__(self, checkpoint: str | Path, confidence: float = 0.35,
                 device: str | None = None, classes: list[int] | None = None):
        path = Path(checkpoint)
        if not path.is_file():
            raise FileNotFoundError(f"Local detector checkpoint not found: {path}")
        if not 0 <= confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError("Install the optional 'ultralytics' package to use local YOLO detection.") from exc
        self.model = YOLO(str(path))
        self.confidence = confidence
        self.device = device
        self.classes = classes
        self.name = "ultralytics_yolo_local_checkpoint"

    def detect(self, image_path: Path) -> list[dict[str, Any]]:
        if not image_path.is_file():
            raise FileNotFoundError(image_path)
        kwargs: dict[str, Any] = {"source": str(image_path), "conf": self.confidence, "verbose": False}
        if self.device:
            kwargs["device"] = self.device
        if self.classes is not None:
            kwargs["classes"] = self.classes
        outputs = self.model.predict(**kwargs)
        if not outputs:
            return []
        result = outputs[0]
        names = result.names
        detections = []
        boxes = result.boxes
        if boxes is None:
            return detections
        for index, box in enumerate(boxes):
            xyxy = box.xyxy[0].tolist()
            class_id = int(box.cls[0].item())
            confidence = float(box.conf[0].item())
            detections.append({
                "detection_id": f"det-{index + 1:04d}",
                "class_id": class_id,
                "class_name": str(names.get(class_id, class_id)),
                "bbox": [round(float(v), 2) for v in xyxy],
                "confidence": round(confidence, 5),
                "subject_id": None,
                "identity_assignment": "unassigned_requires_human_review"
            })
        return detections


def analyze_image_manifest(document: dict[str, Any], detector: Detector,
                           base_dir: str | Path = ".") -> dict[str, Any]:
    images = document.get("images")
    if not isinstance(images, list):
        raise ValueError("input must contain an images list")
    root = Path(base_dir)
    results = []
    for item in images:
        if not isinstance(item, dict) or not item.get("asset_id") or not item.get("image_path"):
            raise ValueError("each image needs asset_id and image_path")
        path = Path(item["image_path"])
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            results.append({"asset_id": item["asset_id"], "status": "not_compared",
                            "reason": "image_file_missing", "detections": []})
            continue
        detections = detector.detect(path)
        results.append({"asset_id": str(item["asset_id"]), "status": "detected",
                        "image_path": str(path), "detections": detections,
                        "detection_count": len(detections)})
    return {
        "schema_version": "1.0.0", "engine": "local_object_detection",
        "detector": detector.name, "model_inference_performed": True,
        "identity_recognition_performed": False,
        "summary": {"image_count": len(results),
                    "detected_image_count": sum(x["status"] == "detected" for x in results),
                    "detection_count": sum(x.get("detection_count", 0) for x in results)},
        "results": results,
        "limitations": [
            "The detector reports trained object classes only; it does not identify a recurring fictional character.",
            "Detection confidence is not identity confidence or continuity confidence.",
            "Wardrobe, hairstyle, prop ownership and scene meaning require specialized models or human review.",
            "No checkpoint is bundled or downloaded; use a legally obtained local weights file."
        ]
    }



def apply_human_identity_review(detection_report: dict[str, Any],
                                review: dict[str, Any]) -> dict[str, Any]:
    """Apply explicit human mappings; the detector never assigns character identity."""
    reviewer = str(review.get("reviewer", "")).strip()
    assignments = review.get("assignments")
    if not reviewer:
        raise ValueError("human identity review requires reviewer")
    if not isinstance(assignments, list):
        raise ValueError("review assignments must be a list")
    lookup: dict[tuple[str, str], str] = {}
    for item in assignments:
        if not isinstance(item, dict):
            raise ValueError("each identity assignment must be an object")
        asset_id = str(item.get("asset_id", "")).strip()
        detection_id = str(item.get("detection_id", "")).strip()
        entity_id = str(item.get("entity_id", "")).strip()
        if not asset_id or not detection_id or not entity_id:
            raise ValueError("each assignment needs asset_id, detection_id and entity_id")
        key = (asset_id, detection_id)
        if key in lookup:
            raise ValueError("duplicate identity assignment")
        lookup[key] = entity_id
    results, used = [], set()
    for image in detection_report.get("results", []):
        asset_id = str(image.get("asset_id", ""))
        observed = []
        for detection in image.get("detections", []):
            key = (asset_id, str(detection.get("detection_id", "")))
            entity_id = lookup.get(key)
            if entity_id:
                used.add(key)
            observed.append({
                "detection_id": detection.get("detection_id"),
                "class_name": detection.get("class_name"),
                "bbox": detection.get("bbox"),
                "confidence": detection.get("confidence"),
                "entity_id": entity_id,
                "identity_assignment": "human_approved" if entity_id else "unassigned"
            })
        results.append({"asset_id": asset_id, "observed_entities": observed})
    if set(lookup) != used:
        raise ValueError("identity review references unknown detections")
    return {
        "schema_version": "1.0.0",
        "reviewer": reviewer,
        "identity_mapping_source": "explicit_human_review",
        "identity_recognition_performed_by_model": False,
        "results": results,
        "unassigned_detection_count": sum(
            1 for image in results for item in image["observed_entities"] if not item["entity_id"]
        ),
        "limitations": [
            "Entity IDs are assigned by the named human reviewer, not inferred by the detector.",
            "Unassigned detections are not confirmed screenplay characters.",
            "Detection boxes and class labels do not verify wardrobe, hairstyle or prop state."
        ]
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local YOLO object detection on generated keyframes.")
    parser.add_argument("input", type=Path, help="JSON with images: [{asset_id, image_path}]")
    parser.add_argument("--checkpoint", required=True, type=Path,
                        help="Path to an already downloaded local YOLO checkpoint")
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    parser.add_argument("--confidence", type=float, default=0.35)
    parser.add_argument("--device", default=None, help="Optional device, e.g. cpu or 0")
    parser.add_argument("--output", type=Path, default=Path("build/local_detection_report.json"))
    args = parser.parse_args()
    detector = UltralyticsYOLODetector(args.checkpoint, args.confidence, args.device)
    document = json.loads(args.input.read_text(encoding="utf-8"))
    report = analyze_image_manifest(document, detector, args.base_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = report["summary"]
    print(f"Detected {summary['detection_count']} objects across {summary['detected_image_count']} images.")


if __name__ == "__main__":
    main()
