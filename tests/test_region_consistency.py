import tempfile
import unittest
from pathlib import Path
from quality.region_consistency import compare_region_consistency


class FakeRegionProvider:
    name = "fake-region-provider"
    def analyze_region(self, path, region_type, entity_id):
        values = {"ref": [1.0, 0.0], "match": [1.0, 0.0],
                  "different": [0.0, 1.0], "missing": None}
        value = values[path.stem]
        return {"embedding": value, "confidence": 0.99, "bbox": [0, 0, 10, 10]} if value else None


class RegionConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for name in ("ref.png", "match.png", "different.png", "missing.png"):
            (self.root / name).write_bytes(b"x")
        self.provider = FakeRegionProvider()
        self.document = {"references": [{"asset_id": "approved-coat", "entity_id": "hero",
            "region_type": "wardrobe", "path": "ref.png"}],
            "candidates": [{"asset_id": "shot-1", "entity_id": "hero",
            "region_type": "wardrobe", "shot_id": "scene-1", "path": "match.png"}]}

    def tearDown(self):
        self.tmp.cleanup()

    def test_matching_wardrobe_passes(self):
        report = compare_region_consistency(self.document, self.provider, self.root)
        self.assertEqual(report["results"][0]["status"], "pass")

    def test_wardrobe_mismatch_requires_review(self):
        self.document["candidates"][0]["path"] = "different.png"
        report = compare_region_consistency(self.document, self.provider, self.root)
        self.assertEqual(report["results"][0]["reason"], "region_appearance_mismatch")

    def test_missing_expected_region_requires_review(self):
        self.document["candidates"][0]["path"] = "missing.png"
        report = compare_region_consistency(self.document, self.provider, self.root)
        self.assertEqual(report["results"][0]["reason"], "expected_region_not_detected")

    def test_unreferenced_region_is_not_compared(self):
        self.document["candidates"][0]["region_type"] = "prop"
        report = compare_region_consistency(self.document, self.provider, self.root)
        self.assertEqual(report["results"][0]["status"], "not_compared")

    def test_lighting_region_is_supported_for_cross_shot_lighting_comparison(self):
        self.document["references"][0]["region_type"] = "lighting"
        self.document["candidates"][0]["region_type"] = "lighting"
        report = compare_region_consistency(self.document, self.provider, self.root)
        self.assertEqual(report["results"][0]["status"], "pass")
        self.assertIn("lighting", report["supported_region_types"])

    def test_invalid_threshold_rejected(self):
        with self.assertRaises(ValueError):
            compare_region_consistency(self.document, self.provider, self.root, threshold=2)


if __name__ == "__main__":
    unittest.main()
