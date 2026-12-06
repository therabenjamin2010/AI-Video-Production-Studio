import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from quality.audio_qc import inspect_audio, build_audio_qc_report


class Result:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


class AudioQCTests(unittest.TestCase):
    def test_missing_file_not_inspected(self):
        report = inspect_audio("/missing/audio.wav")
        self.assertEqual(report["status"], "not_inspected")

    @patch("quality.audio_qc.shutil.which", return_value="/usr/bin/tool")
    @patch("quality.audio_qc.subprocess.run")
    def test_inspects_audio_and_detects_clipping(self, run, which):
        run.side_effect = [
            Result(stdout=json.dumps({"format": {"duration": "2.5", "format_name": "wav"},
                "streams": [{"codec_type": "audio", "codec_name": "pcm_s16le",
                             "sample_rate": "48000", "channels": 2}]})),
            Result(stderr="mean_volume: -12.0 dB\nmax_volume: -0.0 dB")
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mix.wav"
            path.write_bytes(b"audio")
            report = inspect_audio(path)
        self.assertEqual(report["status"], "review")
        self.assertEqual(report["sample_rate"], 48000)
        self.assertTrue(any(x["code"] == "possible_digital_clipping" for x in report["issues"]))

    def test_manifest_requires_assets(self):
        with self.assertRaises(ValueError):
            build_audio_qc_report({})


if __name__ == "__main__":
    unittest.main()
