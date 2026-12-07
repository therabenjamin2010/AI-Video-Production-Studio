import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from production.smoke_tests import run_piper_smoke_test


class PiperSmokeTestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "voices").mkdir()
        self.voice = self.root / "voices/test-voice.onnx"
        self.voice.write_bytes(b"fake model bytes")
        Path(str(self.voice) + ".json").write_text("{}", encoding="utf-8")
        (self.root / "build").mkdir()
        (self.root / "build/resource-inventory.json").write_text(json.dumps({
            "models": [{"name": self.voice.name, "path": "voices/test-voice.onnx",
                        "format": ".onnx", "kind": "piper_voice"}]
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_requires_inventory_and_matching_voice_config(self):
        Path(str(self.voice) + ".json").unlink()
        with patch("production.smoke_tests.shutil.which", return_value="/usr/bin/piper"):
            with self.assertRaisesRegex(ValueError, "config is missing"):
                run_piper_smoke_test(self.root, "voices/test-voice.onnx", "Hello.")

    def test_rejects_model_not_in_latest_inventory(self):
        with self.assertRaisesRegex(ValueError, "not present"):
            run_piper_smoke_test(self.root, "voices/other.onnx", "Hello.")

    def test_rejects_oversized_or_empty_text(self):
        with self.assertRaisesRegex(ValueError, "1-500"):
            run_piper_smoke_test(self.root, "voices/test-voice.onnx", " ")
        with self.assertRaisesRegex(ValueError, "1-500"):
            run_piper_smoke_test(self.root, "voices/test-voice.onnx", "x" * 501)

    def test_runs_piper_and_verifies_generated_wav(self):
        def fake_piper(command, input, capture_output, text, timeout, check):
            output = Path(command[command.index("--output_file") + 1])
            with wave.open(str(output), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(22050)
                wav.writeframes(b"\\x00\\x00" * 2205)
            class Result:
                returncode = 0
                stdout = ""
                stderr = ""
            return Result()

        with patch("production.smoke_tests.shutil.which", return_value="/usr/bin/piper"), \
             patch("production.smoke_tests.subprocess.run", side_effect=fake_piper) as run:
            report = run_piper_smoke_test(self.root, "voices/test-voice.onnx", "Hello there.")
        self.assertEqual(report["status"], "smoke_test_passed")
        self.assertTrue(report["runtime_verified"])
        self.assertEqual(report["sample_rate_hz"], 22050)
        self.assertTrue((self.root / report["output_path"]).is_file())
        self.assertEqual(run.call_args.kwargs["timeout"], 120)


if __name__ == "__main__":
    unittest.main()
