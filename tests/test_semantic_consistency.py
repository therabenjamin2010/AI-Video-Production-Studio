import tempfile
import unittest
from pathlib import Path
from quality.semantic_consistency import compare_visual_assets, cosine_similarity

class FakeEmbedder:
    name="test-embedder"
    def embed(self,path):
        return {"ref.png":[1.0,0.0],"same.png":[1.0,0.0],"different.png":[0.0,1.0]}[path.name]

class SemanticConsistencyTests(unittest.TestCase):
    def test_cosine_similarity(self):
        self.assertAlmostEqual(cosine_similarity([1,0],[1,0]),1.0)
        self.assertAlmostEqual(cosine_similarity([1,0],[0,1]),0.0)

    def test_flags_low_similarity_and_passes_matching_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("ref.png","same.png","different.png"): (Path(tmp)/name).write_bytes(b"x")
            doc={"references":[{"asset_id":"ref1","subject_id":"hero","category":"character","path":"ref.png"}],
                 "candidates":[{"asset_id":"shot1","subject_id":"hero","category":"character","path":"same.png"},
                               {"asset_id":"shot2","subject_id":"hero","category":"character","path":"different.png"}]}
            report=compare_visual_assets(doc,FakeEmbedder(),tmp,0.7)
        self.assertEqual([x["status"] for x in report["results"]],["pass","review"])
        self.assertFalse(report["identity_verification_performed"])

    def test_missing_reference_is_not_compared(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/"candidate.png").write_bytes(b"x")
            report=compare_visual_assets({"references":[],"candidates":[{"asset_id":"a","subject_id":"hero","category":"character","path":"candidate.png"}]},FakeEmbedder(),tmp)
        self.assertEqual(report["results"][0]["reason"],"no_matching_approved_reference")

    def test_missing_candidate_is_not_compared(self):
        report=compare_visual_assets({"references":[],"candidates":[{"asset_id":"a","subject_id":"hero","category":"character","path":"missing.png"}]},FakeEmbedder())
        self.assertEqual(report["results"][0]["reason"],"candidate_image_missing")

    def test_invalid_vectors_rejected(self):
        with self.assertRaises(ValueError): cosine_similarity([1,2],[1])

if __name__=="__main__": unittest.main()
