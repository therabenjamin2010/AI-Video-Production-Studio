import tempfile
import unittest
from pathlib import Path
from quality.appearance_matching import rank_appearance_candidates, cosine_similarity, OpenCLIPAppearanceEmbedder


class FakeEmbedder:
    name = "synthetic_test_embedder"
    def embed(self, image_path, bbox=None):
        return {"hero.png": [1, 0], "villain.png": [0, 1],
                "candidate.png": [0.99, 0.01], "uncertain.png": [0.7, 0.7]}[image_path.name]


class AppearanceMatchingTests(unittest.TestCase):
    def test_ranks_candidates_but_never_assigns_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ["hero.png", "villain.png", "candidate.png"]:
                (root / name).write_bytes(b"image")
            report = rank_appearance_candidates(
                [{"detection_id": "det-1", "image_path": "candidate.png", "shot_id": "shot-7", "frame_id": "frame-2"}],
                [{"entity_id": "hero", "image_path": "hero.png"},
                 {"entity_id": "villain", "image_path": "villain.png"}],
                FakeEmbedder(), root)
        result = report["results"][0]
        self.assertEqual(result["top_candidate_entity_id"], "hero")
        self.assertEqual(result["shot_id"], "shot-7")
        self.assertEqual(result["frame_id"], "frame-2")
        self.assertEqual(result["candidate_strength"], "clear_candidate")
        self.assertEqual(result["assignment_status"], "human_review_required")
        self.assertIsNone(result["approved_entity_id"])
        self.assertFalse(report["identity_assignment_performed"])

    def test_ambiguous_match_is_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ["hero.png", "villain.png", "uncertain.png"]:
                (root / name).write_bytes(b"image")
            report = rank_appearance_candidates(
                [{"detection_id": "det-1", "image_path": "uncertain.png"}],
                [{"entity_id": "hero", "image_path": "hero.png"},
                 {"entity_id": "villain", "image_path": "villain.png"}],
                FakeEmbedder(), root, min_similarity=.5, min_margin=.2)
        self.assertEqual(report["results"][0]["candidate_strength"], "ambiguous_or_weak")

    def test_missing_reference_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(FileNotFoundError, "reference image"):
                rank_appearance_candidates([], [{"entity_id": "hero", "image_path": "missing.png"}],
                                           FakeEmbedder(), tmp)

    def test_cosine_similarity_validation(self):
        self.assertAlmostEqual(cosine_similarity([1, 0], [1, 0]), 1)
        with self.assertRaisesRegex(ValueError, "dimensions"):
            cosine_similarity([1], [1, 2])
        with self.assertRaisesRegex(ValueError, "zero-length"):
            cosine_similarity([0, 0], [1, 0])

    def test_openclip_adapter_requires_explicit_local_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(FileNotFoundError, "checkpoint"):
                OpenCLIPAppearanceEmbedder("ViT-B-32", Path(tmp) / "missing.pt")

    def test_empty_gallery_does_not_invent_a_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "candidate.png").write_bytes(b"image")
            report = rank_appearance_candidates(
                [{"detection_id": "det-1", "image_path": "candidate.png"}],
                [], FakeEmbedder(), root)
        self.assertIsNone(report["results"][0]["top_candidate_entity_id"])
        self.assertEqual(report["summary"]["ambiguous_or_weak_count"], 1)


if __name__ == "__main__":
    unittest.main()
