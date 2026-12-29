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


class SavedRuntimeInspectionTests(unittest.TestCase):
    def test_saved_inspection_requires_fresh_exact_endpoint(self):
        import json
        from datetime import datetime, timezone
        from production.pre_generation_readiness import _load_saved_runtime_inspection
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            report_path = root / "build/runtime-inspection/comfyui-runtime-report.json"
            report_path.parent.mkdir(parents=True)
            report = {"status": "connected", "runtime_verified": True,
                      "server": "http://127.0.0.1:8188",
                      "inspected_at": datetime.now(timezone.utc).isoformat(),
                      "reference_conditioning": {"ipadapter": {"model_inventory": {}}}}
            report_path.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(_load_saved_runtime_inspection(root, "http://127.0.0.1:8188")["status"], "fresh")
            self.assertEqual(_load_saved_runtime_inspection(root, "http://127.0.0.1:8189")["status"], "wrong_server")

    def test_saved_inspection_rejects_stale_report(self):
        import json
        from datetime import datetime, timezone, timedelta
        from production.pre_generation_readiness import _load_saved_runtime_inspection
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            report_path = root / "build/runtime-inspection/comfyui-runtime-report.json"
            report_path.parent.mkdir(parents=True)
            report = {"status": "connected", "runtime_verified": True,
                      "server": "http://127.0.0.1:8188",
                      "inspected_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
                      "reference_conditioning": {"ipadapter": {"model_inventory": {}}}}
            report_path.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(_load_saved_runtime_inspection(root, "http://127.0.0.1:8188")["status"], "stale")
