import unittest

from generation.shot_image_runner import build_shot_image_plan, run_shot_image_generation, validate_reference_audit


class ShotReferenceAuditTests(unittest.TestCase):
    def shot(self, character_ids):
        return {
            "shot_id": "scene-1-shot-1",
            "project_id": "project-1",
            "continuity": {"character_ids": character_ids, "location_id": "archive"},
            "generation": {"image_prompt": "Characters in an archive."},
        }

    def test_reports_all_available_character_references_and_selected_reference(self):
        plan = build_shot_image_plan(
            [self.shot(["mara", "jon"])],
            reference_map={
                "mara": "mara.png", "jon": "jon.png", "archive": "archive.png"
            },
        )
        audit = plan["reference_audit"][0]
        self.assertEqual(audit["status"], "multi_character_single_reference_limit")
        self.assertEqual([item["filename"] for item in audit["available_character_references"]],
                         ["mara.png", "jon.png"])
        self.assertEqual(audit["selected_reference_filename"], "mara.png")
        self.assertEqual(audit["selected_reference_source"], "character_master")
        self.assertTrue(audit["requires_multi_image_conditioning"])
        self.assertEqual(plan["reference_audit_summary"]["shots_requiring_multi_image_conditioning"], 1)

    def test_reports_missing_character_reference_ids(self):
        plan = build_shot_image_plan(
            [self.shot(["mara", "jon"])],
            reference_map={"mara": "mara.png"},
        )
        audit = plan["reference_audit"][0]
        self.assertEqual(audit["missing_character_reference_ids"], ["jon"])
        self.assertEqual(audit["status"], "missing_character_references")
        self.assertEqual(plan["reference_audit_summary"]["shots_missing_character_references"], 1)

    def test_environment_reference_is_fallback_after_character_references(self):
        plan = build_shot_image_plan(
            [self.shot(["mara"])],
            reference_map={"archive": "archive.png"},
        )
        audit = plan["reference_audit"][0]
        self.assertEqual(audit["selected_reference_filename"], "archive.png")
        self.assertEqual(audit["selected_reference_source"], "environment_master")
        self.assertEqual(audit["status"], "missing_character_references")

    def test_explicit_shot_reference_has_highest_priority(self):
        shot = self.shot(["mara", "jon"])
        shot["generation"]["reference_image_filename"] = "approved-shot.png"
        plan = build_shot_image_plan(
            [shot], reference_map={"mara": "mara.png", "jon": "jon.png"}
        )
        audit = plan["reference_audit"][0]
        self.assertEqual(audit["selected_reference_filename"], "approved-shot.png")
        self.assertEqual(audit["selected_reference_source"], "explicit_shot")
        self.assertTrue(audit["requires_multi_image_conditioning"])

    def test_strict_preflight_stops_before_generation_on_multi_character_limit(self):
        class NeverRunAdapter:
            name = "never-run"
            def generate(self, request):
                raise AssertionError("generation must not start after a failed preflight")
        with self.assertRaisesRegex(ValueError, "strict continuity preflight failed"):
            run_shot_image_generation(
                [self.shot(["mara", "jon"])], NeverRunAdapter(),
                reference_map={"mara": "mara.png", "jon": "jon.png"},
                strict_continuity=True,
            )

    def test_non_strict_audit_returns_actionable_blockers(self):
        plan = build_shot_image_plan(
            [self.shot(["mara", "jon"])],
            reference_map={"mara": "mara.png", "jon": "jon.png"},
        )
        blockers = validate_reference_audit(plan)
        self.assertEqual(len(blockers), 1)
        self.assertIn("multiple character references", blockers[0])

    def test_rejects_malformed_character_id_list(self):
        shot = self.shot(["mara"])
        shot["continuity"]["character_ids"] = "mara"
        with self.assertRaises(ValueError):
            build_shot_image_plan([shot])


if __name__ == "__main__":
    unittest.main()
