import tempfile
import unittest
import wave
from pathlib import Path

from audio.generative import ProceduralAudioGenerator, generate_unmatched_events


class ProceduralAudioTests(unittest.TestCase):
    def test_generates_real_wav_with_expected_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rain.wav"
            result = ProceduralAudioGenerator().generate(
                "steady rain and storm ambience", 2.0, path, seed=17
            )
            self.assertEqual(result["status"], "generated")
            self.assertEqual(result["execution_mode"], "procedural_synthesis")
            self.assertEqual(result["audio_kind"], "rain")
            self.assertTrue(path.is_file())
            with wave.open(str(path), "rb") as wav:
                self.assertEqual(wav.getframerate(), 24000)
                self.assertEqual(wav.getnchannels(), 1)
                self.assertEqual(wav.getnframes(), 48000)
                self.assertEqual(wav.getsampwidth(), 2)

    def test_is_deterministic_for_same_seed(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.wav", Path(tmp) / "b.wav"
            generator = ProceduralAudioGenerator()
            generator.generate("wind ambience", 0.25, a, seed=9)
            generator.generate("wind ambience", 0.25, b, seed=9)
            self.assertEqual(a.read_bytes(), b.read_bytes())

    def test_generates_missing_sfx_and_music_through_fallback(self):
        plan = {"events": [
            {"event_id": "rain-1", "kind": "ambience", "description": "rain",
             "duration_seconds": 1.5, "status": "unmatched"},
            {"event_id": "score-1", "kind": "music", "description": "cinematic score",
             "duration_seconds": 2.0, "status": "unmatched"},
        ]}
        with tempfile.TemporaryDirectory() as tmp:
            backend = ProceduralAudioGenerator()
            result = generate_unmatched_events(
                plan, Path(tmp), backend, seed=3, music_backend=backend
            )
            self.assertEqual(result["generation"]["generated_count"], 2)
            self.assertTrue(all(e["status"] == "generated" for e in result["events"]))
            self.assertTrue(all(Path(e["audio_file"]).is_file() for e in result["events"]))
            self.assertEqual(result["events"][1]["generation_backend"], "procedural-audio-v1")

    def test_rejects_invalid_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                ProceduralAudioGenerator().generate("rain", 0, Path(tmp) / "bad.wav")


if __name__ == "__main__":
    unittest.main()
