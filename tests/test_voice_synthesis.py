import unittest
from voice.synthesis import build_dialogue_requests, run_synthesis


class VoiceSynthesisTests(unittest.TestCase):
    def setUp(self):
        self.scenes = [
            {"scene_id": "scene-001", "dialogue_blocks": [
                {"character_id": "mara", "text": "Hello there.", "parenthetical": "quietly"},
                {"character_id": "noah", "text": "I heard you."}]},
            {"scene_id": "scene-002", "dialogue_blocks": [
                {"character_id": "mara", "text": "Let's go."}]},
        ]
        self.cast = {"assignments": [
            {"character_id": "mara", "voice_profile": {
                "voice_profile_id": "voice-mara", "project_id": "film-1",
                "voice_id": "en_US-mara", "provider": "piper",
                "model_name": "models/mara.onnx", "language": "en-US",
                "speaking_rate": 1.0, "status": "approved"}},
            {"character_id": "noah", "voice_profile": {
                "voice_profile_id": "voice-noah", "project_id": "film-1",
                "voice_id": "en_GB-noah", "provider": "piper",
                "model_name": "models/noah.onnx", "language": "en-GB",
                "status": "approved"}},
        ]}

    def test_reuses_character_voice_across_scenes(self):
        requests = build_dialogue_requests(self.scenes, self.cast)
        mara = [x for x in requests if x["character_id"] == "mara"]
        self.assertEqual(len(mara), 2)
        self.assertEqual({x["voice_id"] for x in mara}, {"en_US-mara"})
        self.assertEqual(len({x["output_file"] for x in mara}), 2)

    def test_requires_approval_by_default(self):
        cast = {"assignments": [dict(self.cast["assignments"][0],
                 voice_profile={**self.cast["assignments"][0]["voice_profile"], "status": "auditioning"})]}
        with self.assertRaisesRegex(ValueError, "not approved"):
            build_dialogue_requests(self.scenes[:1], cast)

    def test_missing_character_voice_fails(self):
        with self.assertRaisesRegex(ValueError, "no approved voice profile"):
            build_dialogue_requests(self.scenes, {"assignments": [self.cast["assignments"][0]]})

    def test_mock_is_explicitly_simulated(self):
        result = run_synthesis(build_dialogue_requests(self.scenes, self.cast), "mock")
        self.assertEqual(result["dialogue_count"], 3)
        self.assertEqual(result["simulated_count"], 3)
        self.assertTrue(all(x["audio_file"] is None for x in result["results"]))

    def test_unknown_backend_fails(self):
        with self.assertRaises(ValueError):
            run_synthesis([], "cloud")


if __name__ == "__main__":
    unittest.main()
