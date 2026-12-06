import tempfile
import unittest
from pathlib import Path
from quality.face_identity import match_character_faces, cosine_similarity


class FakeDetector:
    name = "fake_detector"
    def detect(self, image_path):
        return [{"bbox": [0, 0, 10, 10], "detector_confidence": 0.99}]


class FakeEmbedder:
    name = "fake_embedder"
    def embed_face(self, image_path, bbox):
        return [1.0, 0.0] if "hero" in image_path.name else [0.0, 1.0]


class FaceIdentityTests(unittest.TestCase):
    def test_cosine_similarity(self):
        self.assertAlmostEqual(cosine_similarity([1, 0], [1, 0]), 1.0)

    def test_matches_reference_character(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("hero_reference.png", "shot_hero.png"):
                (root / name).write_bytes(b"fixture")
            report = match_character_faces({
                "references": [{"character_id": "hero", "path": "hero_reference.png"}],
                "frames": [{"timestamp_seconds": 1.0, "path": "shot_hero.png"}]},
                FakeDetector(), FakeEmbedder(), root)
            self.assertEqual(report["results"][0]["faces"][0]["character_id"], "hero")
            self.assertTrue(report["identity_recognition_performed"])

    def test_ambiguous_match_not_auto_assigned(self):
        class TwoCharacterEmbedder(FakeEmbedder):
            def embed_face(self, image_path, bbox):
                return [1.0, 0.0]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("hero.png", "villain.png", "frame.png"):
                (root / name).write_bytes(b"fixture")
            report = match_character_faces({
                "references": [{"character_id": "hero", "path": "hero.png"},
                               {"character_id": "villain", "path": "villain.png"}],
                "frames": [{"timestamp_seconds": 2, "path": "frame.png"}]},
                FakeDetector(), TwoCharacterEmbedder(), root,
                threshold=0.5, ambiguity_margin=0.1)
            self.assertEqual(report["results"][0]["faces"][0]["status"], "ambiguous")
            self.assertIsNone(report["results"][0]["faces"][0]["character_id"])


if __name__ == "__main__":
    unittest.main()
