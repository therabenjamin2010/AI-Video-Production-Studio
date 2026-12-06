import unittest
from quality.visual_consistency import build_visual_consistency_report


class UnifiedVisualConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {"results": [{"asset_id": "shot-a", "status": "success"},
                                     {"asset_id": "shot-b", "status": "success"}]}

    def test_all_enabled_checks_pass(self):
        report = build_visual_consistency_report(self.manifest,
            technical={"assets": [{"asset_id": "shot-a", "status": "inspected"},
                                  {"asset_id": "shot-b", "status": "inspected"}]},
            regions={"results": [{"asset_id": "shot-a", "status": "pass"},
                                 {"asset_id": "shot-b", "status": "pass"}]})
        self.assertEqual(report["summary"]["pass_count"], 2)

    def test_missing_entry_from_enabled_check_requires_review(self):
        report = build_visual_consistency_report(self.manifest,
            face={"results": [{"asset_id": "shot-a", "status": "pass"}]})
        self.assertEqual(report["assets"][1]["decision"], "review")
        self.assertIn("face_result_missing", report["assets"][1]["reason_codes"])

    def test_mismatch_requires_review(self):
        report = build_visual_consistency_report(self.manifest,
            regions={"results": [{"asset_id": "shot-a", "status": "review",
                                  "reason": "region_appearance_mismatch"}]})
        self.assertEqual(report["assets"][0]["decision"], "review")

    def test_generation_failure_is_blocked(self):
        manifest = {"results": [{"asset_id": "shot-a", "status": "failed"}]}
        report = build_visual_consistency_report(manifest)
        self.assertEqual(report["assets"][0]["decision"], "blocked")

    def test_film_continuity_is_an_enabled_unified_check(self):
        report = build_visual_consistency_report(self.manifest,
            film_continuity={"results": [
                {"asset_id": "shot-a", "status": "pass"},
                {"asset_id": "shot-b", "status": "review", "issues": [{"code": "wardrobe_mismatch"}]}
            ]})
        self.assertTrue(report["enabled_checks"]["film_continuity"])
        self.assertEqual(report["assets"][0]["decision"], "pass")
        self.assertEqual(report["assets"][1]["decision"], "review")

    def test_no_configured_checks_is_not_misrepresented_as_visual_analysis(self):
        report = build_visual_consistency_report(self.manifest)
        self.assertEqual(report["summary"]["pass_count"], 2)
        self.assertFalse(any(report["enabled_checks"].values()))


if __name__ == "__main__":
    unittest.main()
