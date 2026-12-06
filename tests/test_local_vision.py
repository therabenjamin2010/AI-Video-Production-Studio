import tempfile
import unittest
from pathlib import Path
from quality.local_vision import analyze_image_manifest, UltralyticsYOLODetector, apply_human_identity_review


class FakeDetector:
    name = "fake_local_detector"
    def detect(self, image_path):
        return [{"detection_id": "det-0001", "class_name": "person",
                 "bbox": [1, 2, 30, 40], "confidence": 0.91,
                 "subject_id": None,
                 "identity_assignment": "unassigned_requires_human_review"}]


class LocalVisionTests(unittest.TestCase):
    def test_manifest_runs_detector_for_existing_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "frame.jpg"
            image.write_bytes(b"placeholder")
            report = analyze_image_manifest({"images": [
                {"asset_id": "shot-1", "image_path": "frame.jpg"}]}, FakeDetector(), tmp)
        self.assertTrue(report["model_inference_performed"])
        self.assertFalse(report["identity_recognition_performed"])
        self.assertEqual(report["summary"]["detection_count"], 1)
        self.assertIsNone(report["results"][0]["detections"][0]["subject_id"])

    def test_missing_image_is_not_compared(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = analyze_image_manifest({"images": [
                {"asset_id": "shot-1", "image_path": "missing.jpg"}]}, FakeDetector(), tmp)
        self.assertEqual(report["results"][0]["status"], "not_compared")

    def test_bad_manifest_rejected(self):
        with self.assertRaisesRegex(ValueError, "images list"):
            analyze_image_manifest({}, FakeDetector())

    def test_local_checkpoint_must_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(FileNotFoundError, "checkpoint"):
                UltralyticsYOLODetector(Path(tmp) / "missing.pt")

    def test_confidence_range_validated_before_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / "weights.pt"
            checkpoint.write_bytes(b"weights")
            with self.assertRaisesRegex(ValueError, "confidence"):
                UltralyticsYOLODetector(checkpoint, confidence=1.5)

    def test_identity_mapping_requires_named_human_reviewer(self):
        detections = {"results": [{"asset_id": "shot-1", "detections": [
            {"detection_id": "det-0001", "class_name": "person", "bbox": [1, 2, 3, 4], "confidence": 0.9}
        ]}]}
        with self.assertRaisesRegex(ValueError, "reviewer"):
            apply_human_identity_review(detections, {"assignments": []})

    def test_human_mapping_assigns_entity_and_keeps_unassigned_detections(self):
        detections = {"results": [{"asset_id": "shot-1", "detections": [
            {"detection_id": "det-0001", "class_name": "person", "bbox": [1, 2, 3, 4], "confidence": 0.9},
            {"detection_id": "det-0002", "class_name": "cup", "bbox": [5, 6, 7, 8], "confidence": 0.8}
        ]}]}
        report = apply_human_identity_review(detections, {"reviewer": "director",
            "assignments": [{"asset_id": "shot-1", "detection_id": "det-0001", "entity_id": "hero"}]})
        self.assertEqual(report["results"][0]["observed_entities"][0]["entity_id"], "hero")
        self.assertIsNone(report["results"][0]["observed_entities"][1]["entity_id"])
        self.assertEqual(report["unassigned_detection_count"], 1)
        self.assertFalse(report["identity_recognition_performed_by_model"])

    def test_mapping_to_unknown_detection_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown detections"):
            apply_human_identity_review({"results": []}, {"reviewer": "director",
                "assignments": [{"asset_id": "shot-1", "detection_id": "missing", "entity_id": "hero"}]})

if __name__ == "__main__":
    unittest.main()
