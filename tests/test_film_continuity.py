import unittest
from quality.film_continuity import audit_film_continuity


class FilmContinuityTests(unittest.TestCase):
    def shot(self, shot_id, sequence, expected, observed):
        return {"shot_id": shot_id, "sequence": sequence,
                "expected_entities": expected, "observed_entities": observed}

    def test_consecutive_shots_link_same_entity(self):
        entity = {"entity_id": "hero", "wardrobe": "blue-coat", "props": ["key"]}
        report = audit_film_continuity({"shots": [
            self.shot("s1", 1, [entity], [entity]),
            self.shot("s2", 2, [entity], [entity])]})
        self.assertEqual(report["summary"]["pass_count"], 2)
        self.assertEqual(report["continuity_edges"][0]["entity_id"], "hero")

    def test_missing_expected_entity_requires_review(self):
        report = audit_film_continuity({"shots": [self.shot("s1", 1,
            [{"entity_id": "hero"}], [])]})
        self.assertEqual(report["results"][0]["status"], "review")
        self.assertEqual(report["results"][0]["issues"][0]["code"], "expected_entity_missing")

    def test_unexpected_entity_requires_review(self):
        report = audit_film_continuity({"shots": [self.shot("s1", 1, [],
            [{"entity_id": "stranger"}])]})
        self.assertEqual(report["results"][0]["issues"][0]["code"], "unexpected_entity_observed")

    def test_wardrobe_mismatch_requires_review(self):
        report = audit_film_continuity({"shots": [self.shot("s1", 1,
            [{"entity_id": "hero", "wardrobe": "blue"}],
            [{"entity_id": "hero", "wardrobe": "red"}])]})
        self.assertIn("entity_state_mismatch", [x["code"] for x in report["results"][0]["issues"]])

    def test_context_mismatch_requires_review(self):
        report = audit_film_continuity({"shots": [self.shot("s1", 1,
            [{"entity_id": "hero", "location_id": "kitchen"}],
            [{"entity_id": "hero", "location_id": "street"}])]})
        self.assertIn("shot_context_mismatch", [x["code"] for x in report["results"][0]["issues"]])

    def test_order_is_sequence_based(self):
        report = audit_film_continuity({"shots": [
            self.shot("s2", 2, [{"entity_id": "hero"}], [{"entity_id": "hero"}]),
            self.shot("s1", 1, [{"entity_id": "hero"}], [{"entity_id": "hero"}])]})
        self.assertEqual([x["shot_id"] for x in report["results"]], ["s1", "s2"])

    def test_duplicate_entity_ids_rejected(self):
        with self.assertRaisesRegex(ValueError, "unique"):
            audit_film_continuity({"shots": [self.shot("s1", 1,
                [{"entity_id": "hero"}, {"entity_id": "hero"}], [])]})

    def test_no_observations_is_not_a_pass(self):
        report = audit_film_continuity({"shots": [self.shot("s1", 1, [], [])]})
        self.assertEqual(report["results"][0]["status"], "not_compared")
        self.assertFalse(report["inference_performed"])


if __name__ == "__main__":
    unittest.main()
