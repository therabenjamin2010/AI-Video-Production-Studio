import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from voice.acoustic_audit import audit_character_voice, measure_voice_clip


def write_tone(path: Path, *, frequency: float, amplitude: float = 0.25,
               duration: float = 0.4, rate: int = 22050) -> None:
    samples = [
        int(32767 * amplitude * math.sin(2 * math.pi * frequency * i / rate))
        for i in range(int(duration * rate))
    ]
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(struct.pack("<" + "h" * len(samples), *samples))


class VoiceAcousticAuditTests(unittest.TestCase):
    def test_measures_pcm_wav(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "line.wav"
            write_tone(path, frequency=180)
            measured = measure_voice_clip(path)
            self.assertAlmostEqual(measured["duration_seconds"], 0.4, places=2)
            self.assertEqual(measured["sample_rate"], 22050)
            self.assertLess(measured["rms_dbfs"], 0)

    def test_same_character_clips_return_screening_result_not_identity_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.wav", Path(tmp) / "b.wav"
            write_tone(a, frequency=180)
            write_tone(b, frequency=185)
            result = audit_character_voice([
                {"character_id": "mara", "path": str(a)},
                {"character_id": "mara", "path": str(b)},
            ])
            self.assertEqual(result["clip_count"], 2)
            self.assertFalse(result["speaker_identity_verified"])
            self.assertTrue(result["human_audition_required"])
            self.assertIn(result["status"], {"screening_passed", "review_required"})

    def test_rejects_mixed_character_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.wav", Path(tmp) / "b.wav"
            write_tone(a, frequency=180)
            write_tone(b, frequency=185)
            with self.assertRaises(ValueError):
                audit_character_voice([
                    {"character_id": "mara", "path": str(a)},
                    {"character_id": "noah", "path": str(b)},
                ])

    def test_flags_large_level_variation(self):
        with tempfile.TemporaryDirectory() as tmp:
            quiet, loud = Path(tmp) / "quiet.wav", Path(tmp) / "loud.wav"
            write_tone(quiet, frequency=180, amplitude=0.01)
            write_tone(loud, frequency=180, amplitude=0.7)
            result = audit_character_voice([
                {"character_id": "mara", "path": str(quiet)},
                {"character_id": "mara", "path": str(loud)},
            ])
            self.assertIn("large_recording_level_variation", result["flags"])
            self.assertEqual(result["status"], "review_required")


if __name__ == "__main__":
    unittest.main()
