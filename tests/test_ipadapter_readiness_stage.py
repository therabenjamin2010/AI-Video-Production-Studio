import tempfile
import unittest
from pathlib import Path

from production.pre_generation_readiness import _ipadapter_multireference_readiness


class IPAdapterReadinessStageTests(unittest.TestCase):
    def test_candidate_remains_disabled_when_not_configured(self):
        with tempfile.TemporaryDirectory() as folder:
            result = _ipadapter_multireference_readiness(Path(folder), "http://127.0.0.1:8188")
        self.assertEqual(result["status"], "not_configured")
        self.assertFalse(result["generation_started"])
        self.assertFalse(result["workflow_submitted"])

    def test_invalid_candidate_json_is_blocked_without_server_access(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            workflow = root / "workflows"
            review = root / "build"
            workflow.mkdir()
            review.mkdir()
            (workflow / "ipadapter_multireference_still_api.json").write_text("{", encoding="utf-8")
            (review / "ipadapter_compatibility_review.json").write_text("{}", encoding="utf-8")
            result = _ipadapter_multireference_readiness(root, "http://127.0.0.1:8188")
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["workflow_submitted"])


if __name__ == "__main__":
    unittest.main()
