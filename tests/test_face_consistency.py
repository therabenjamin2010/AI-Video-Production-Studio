import tempfile
import unittest
from pathlib import Path

from quality.face_consistency import compare_face_appearance


class FakeFaceProvider:
    name = "fake-local-test-provider"

    def analyze(self, path):
        return {
            "reference.png": [{"bbox": [0, 0, 10, 10], "embedding": [1.0, 0.0], "confidence": 0.99}],
            "match.png": [{"bbox": [1, 1, 11, 11], "embedding": [1.0, 0.0], "confidence": 0.98}],
            "mismatch.png": [{"bbox": [1, 1, 11, 11], "embedding": [0.0, 1.0], "confidence": 0.98}],
            "multiple.png": [{"bbox": [0, 0, 10, 10], "embedding": [1.0, 0.0], "confidence": 0.99},
                             {"bbox": [20, 0, 30, 10], "embedding": [1.0, 0.0], "confidence": 0.99}],
            "none.png": [],
        }[path.name]


class FaceConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for name in ("reference.png", "match.png", "mismatch.png", "multiple.png", "none.png"):
            (self.root / name).write_bytes(b"test")
        self.provider = FakeFaceProvider()

    def tearDown(self):
        self.tmp.cleanup()

    def doc(self, candidate):
        return {"references": [{"asset_id": "approved-hero-face", "subject_id": "hero",
                                "path": "reference.png"}],
                "candidates": [{"asset_id": "shot-1", "subject_id": "hero", "path": candidate}]}

    def test_matching_face_passes_as_similarity_signal(self):
        report = compare_face_appearance(self.doc("match.png"), self.provider, self.root, 0.7)
        self.assertEqual(report["results"][0]["status"], "pass")
        self.assertFalse(report["real_person_identity_recognition_performed"])

    def test_mismatching_face_is_flagged_for_review(self):
        report = compare_face_appearance(self.doc("mismatch.png"), self.provider, self.root, 0.7)
        self.assertEqual(report["results"][0]["status"], "review")

    def test_multiple_faces_require_review(self):
        report = compare_face_appearance(self.doc("multiple.png"), self.provider, self.root, 0.7)
        self.assertEqual(report["results"][0]["reason"], "multiple_faces_detected")

    def test_no_detected_face_requires_review(self):
        report = compare_face_appearance(self.doc("none.png"), self.provider, self.root)
        self.assertEqual(report["results"][0]["reason"], "no_confident_face_detected")

    def test_missing_reference_is_not_compared(self):
        report = compare_face_appearance({"references": [], "candidates": [
            {"asset_id": "shot-1", "subject_id": "hero", "path": "match.png"}]},
            self.provider, self.root)
        self.assertEqual(report["results"][0]["status"], "not_compared")

    def test_bad_threshold_rejected(self):
        with self.assertRaises(ValueError):
            compare_face_appearance(self.doc("match.png"), self.provider, self.root, 1.5)


if __name__ == "__main__":
    unittest.main()
