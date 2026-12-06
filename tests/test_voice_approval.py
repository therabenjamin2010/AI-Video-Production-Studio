import unittest
from voice.approve_cast import approve_voice_cast


class VoiceApprovalTests(unittest.TestCase):
    def setUp(self):
        self.recommendations = {"assignments": [
            {"character_id": "hero", "candidate_voice_id": "voice-a",
             "voice_profile": {"status": "auditioning", "voice_id": "voice-a"}},
            {"character_id": "villain", "candidate_voice_id": "voice-b",
             "voice_profile": {"status": "auditioning", "voice_id": "voice-b"}}]}

    def test_explicit_approval_promotes_profiles(self):
        result = approve_voice_cast(self.recommendations, {"approvals": [
            {"character_id": "hero", "voice_id": "voice-a", "approved": True},
            {"character_id": "villain", "voice_id": "voice-b", "approved": True}]})
        self.assertEqual(result["status"], "approved")
        self.assertEqual(result["approved_count"], 2)

    def test_rejection_keeps_cast_unapproved(self):
        result = approve_voice_cast(self.recommendations, {"approvals": [
            {"character_id": "hero", "approved": True},
            {"character_id": "villain", "approved": False}]})
        self.assertEqual(result["status"], "review_required")
        self.assertEqual(result["assignments"][1]["voice_profile"]["status"], "rejected")

    def test_missing_decision_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "missing explicit"):
            approve_voice_cast(self.recommendations, {"approvals": [
                {"character_id": "hero", "approved": True}]})

    def test_voice_substitution_is_not_silently_accepted(self):
        with self.assertRaisesRegex(ValueError, "does not match"):
            approve_voice_cast(self.recommendations, {"approvals": [
                {"character_id": "hero", "voice_id": "other", "approved": True},
                {"character_id": "villain", "approved": True}]})


if __name__ == "__main__":
    unittest.main()
