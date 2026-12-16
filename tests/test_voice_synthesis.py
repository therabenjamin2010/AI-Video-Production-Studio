import unittest
from pathlib import Path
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


    def test_piper_adapter_validates_and_records_wav_metadata(self):
        import tempfile
        from voice.synthesis import synthesize_with_piper

        with tempfile.TemporaryDirectory() as folder:
            executable = Path(folder) / "fake-piper"
            script = (
                "#!/usr/bin/env python3\n"
                "import sys, wave\n"
                "target = sys.argv[sys.argv.index('--output_file') + 1]\n"
                "with wave.open(target, 'wb') as wav:\n"
                "    wav.setnchannels(1)\n"
                "    wav.setsampwidth(2)\n"
                "    wav.setframerate(16000)\n"
                "    wav.writeframes(bytes(16000))\n"
                "sys.stdin.read()\n"
            )
            executable.write_text(script)
            executable.chmod(0o755)
            model = Path(folder) / "fake-model.onnx"
            model.write_bytes(b"fake-model-bytes")
            request = {"dialogue_id": "scene-1-mara-001", "voice_profile_id": "voice-mara",
                       "model_name": str(model), "text": "Hello",
                       "output_file": str(Path(folder) / "line.wav"), "speaking_rate": 1.0}
            result = synthesize_with_piper(request, str(executable))
            self.assertEqual(result["status"], "generated")
            self.assertEqual(result["duration_seconds"], 0.5)
            self.assertEqual(result["sample_rate"], 16000)
            self.assertEqual(result["channels"], 1)
            import hashlib
            self.assertEqual(result["model_file_bytes"], len(b"fake-model-bytes"))
            self.assertEqual(result["model_sha256"], hashlib.sha256(b"fake-model-bytes").hexdigest())


if __name__ == "__main__":
    unittest.main()
