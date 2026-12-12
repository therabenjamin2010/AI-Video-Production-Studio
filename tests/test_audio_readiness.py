import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.audio_readiness import assess_audio_readiness


class AudioReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    @patch("production.audio_readiness._inspect_acestep")
    @patch("production.audio_readiness._inspect_moss")
    @patch("production.audio_readiness.shutil.which")
    def test_reports_ready_local_prerequisites_without_generating(self, which, moss, ace):
        model = self.root / "voices/mara.onnx"
        model.parent.mkdir()
        model.write_bytes(b"onnx")
        Path(str(model) + ".json").write_text("{}")
        catalog = self.root / "voices/catalog.json"
        catalog.write_text(json.dumps({"voices": [{"voice_id": "mara", "model_name": "voices/mara.onnx"}]}))
        which.side_effect = lambda name: "/usr/bin/piper" if name == "piper" else "/usr/bin/python"
        moss.return_value = {"status": "ready", "cuda_available": True}
        ace.return_value = {"status": "ready"}
        report = assess_audio_readiness(self.root, voice_catalog_file="voices/catalog.json")
        self.assertEqual(report["status"], "ready")
        self.assertFalse(report["generation_started"])
        self.assertFalse(report["real_audio_generated"])

    @patch("production.audio_readiness._inspect_acestep")
    @patch("production.audio_readiness._inspect_moss")
    @patch("production.audio_readiness.shutil.which", return_value=None)
    def test_missing_piper_and_catalog_are_blocked(self, which, moss, ace):
        moss.return_value = {"status": "blocked", "error": "missing package"}
        ace.return_value = {"status": "blocked", "error": "offline"}
        report = assess_audio_readiness(self.root)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["checks"]["piper"]["status"], "blocked")
        self.assertEqual(report["checks"]["piper_voice_catalog"]["status"], "not_configured")

    @patch("production.audio_readiness._inspect_acestep")
    @patch("production.audio_readiness._inspect_moss")
    @patch("production.audio_readiness.shutil.which", return_value=None)
    def test_invalid_utf8_voice_catalog_returns_blocked_instead_of_crashing(self, which, moss, ace):
        (self.root / "voices.json").write_bytes(b"\\xff\\xfe")
        moss.return_value = {"status": "blocked", "error": "missing package"}
        ace.return_value = {"status": "blocked", "error": "offline"}
        report = assess_audio_readiness(self.root, voice_catalog_file="voices.json")
        catalog = report["checks"]["piper_voice_catalog"]
        self.assertEqual(catalog["status"], "blocked")
        self.assertIn("Could not read voice catalog", catalog["error"])

    def test_rejects_voice_catalog_path_traversal(self):
        report = assess_audio_readiness(self.root, voice_catalog_file="../outside.json")
        self.assertEqual(report["checks"]["piper_voice_catalog"]["status"], "blocked")
        self.assertIn("escapes", report["checks"]["piper_voice_catalog"]["error"])

    @patch("production.audio_readiness._inspect_acestep")
    @patch("production.audio_readiness._inspect_moss")
    @patch("production.audio_readiness.shutil.which", return_value="/usr/bin/piper")
    def test_missing_voice_companion_config_is_reported(self, which, moss, ace):
        model = self.root / "mara.onnx"
        model.write_bytes(b"onnx")
        (self.root / "voices.json").write_text(json.dumps({"voices": [
            {"voice_id": "mara", "model_name": "mara.onnx"}]}))
        moss.return_value = {"status": "blocked", "error": "missing package"}
        ace.return_value = {"status": "blocked", "error": "offline"}
        report = assess_audio_readiness(self.root, voice_catalog_file="voices.json")
        self.assertEqual(report["checks"]["piper_voice_catalog"]["status"], "blocked")
        self.assertIn("companion", report["checks"]["piper_voice_catalog"]["problems"][0])


if __name__ == "__main__":
    unittest.main()
