import unittest
from voice.casting import _maximum_weight_assignment, match_character_voices, normalize_voice_catalog, score_voice_match

class VoiceCastingTests(unittest.TestCase):
    def setUp(self):
        self.briefs = [
            {"character_id": "mara", "voice_profile_id": "voice-mara", "project_id": "film-1",
             "language": "en-US", "accent": "American", "pitch": "medium-low",
             "timbre": "warm clear", "delivery_style": "calm measured", "age_quality": "adult"},
            {"character_id": "noah", "voice_profile_id": "voice-noah", "project_id": "film-1",
             "language": "en-US", "accent": "British", "pitch": "low",
             "timbre": "rough resonant", "delivery_style": "measured serious", "age_quality": "mature"}
        ]
        self.catalog = [
            {"voice_id": "voice-a", "provider": "piper", "model_name": "en_US-voice-a",
             "model_version": "1", "language": "en-US", "accent": "American",
             "pitch": "medium-low", "timbre": "warm clear", "delivery_style": "calm measured", "age_quality": "adult"},
            {"voice_id": "voice-b", "provider": "piper", "model_name": "en_GB-voice-b",
             "model_version": "1", "language": "en-GB", "accent": "British",
             "pitch": "low", "timbre": "rough resonant", "delivery_style": "measured serious", "age_quality": "mature"}
        ]

    def test_assigns_best_distinct_voice_per_character(self):
        result = match_character_voices(self.briefs, self.catalog)
        mapping = {item["character_id"]: item["candidate_voice_id"] for item in result["assignments"]}
        self.assertEqual(mapping, {"mara": "voice-a", "noah": "voice-b"})
        self.assertEqual(result["unique_voice_count"], 2)
        self.assertEqual(result["status"], "audition_recommendations")
        self.assertTrue(all(item["voice_profile"]["status"] == "auditioning" for item in result["assignments"]))

    def test_assignment_maximizes_total_match_not_greedy_first_choice(self):
        # Character A can use either voice, but character B can only use voice 1.
        # Greedy A->voice 1 would force B onto a poor match; global matching avoids that.
        result = _maximum_weight_assignment([[95.0, 90.0], [94.0, None]])
        self.assertEqual(result, [1, 0])

    def test_assignment_rejects_impossible_language_coverage(self):
        with self.assertRaises(ValueError):
            match_character_voices(
                [{"character_id": "one", "language": "fr-FR"},
                 {"character_id": "two", "language": "de-DE"}],
                [{"voice_id": "english", "language": "en-US"},
                 {"voice_id": "french", "language": "fr-FR"}],
            )

    def test_language_mismatch_is_excluded(self):
        brief = {"language": "fr-FR", "accent": "French"}
        candidate = {"language": "en-US", "accent": "American"}
        self.assertIsNone(score_voice_match(brief, candidate))

    def test_refuses_to_reuse_voice_for_two_principal_characters(self):
        with self.assertRaises(ValueError):
            match_character_voices(self.briefs, self.catalog[:1])

    def test_rejects_duplicate_catalog_voice_ids(self):
        with self.assertRaises(ValueError):
            match_character_voices(self.briefs[:1], [self.catalog[0], self.catalog[0]])

    def test_normalizes_downloader_catalog_object(self):
        wrapped = {"schema_version": "1.0.0", "voices": self.catalog}
        self.assertEqual(normalize_voice_catalog(wrapped), self.catalog)

    def test_rejects_invalid_catalog_shape(self):
        with self.assertRaises(ValueError):
            normalize_voice_catalog({"items": self.catalog})

    def test_match_score_is_bounded(self):
        score = score_voice_match(self.briefs[0], self.catalog[0])
        self.assertGreaterEqual(score, 0)
        self.assertLessEqual(score, 100)

if __name__ == "__main__":
    unittest.main()
