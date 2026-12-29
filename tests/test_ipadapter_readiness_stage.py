import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from production.pre_generation_readiness import (
    _ipadapter_multireference_readiness,
    _load_saved_runtime_inspection,
)


SERVER = "http://127.0.0.1:8188"


def write_runtime_report(root: Path, **overrides):
    report = {
        "status": "connected",
        "runtime_verified": True,
        "server": SERVER,
        "inspected_at": datetime.now(timezone.utc).isoformat(),
        "reference_conditioning": {"ipadapter": {"model_inventory": {}}},
    }
    report.update(overrides)
    path = root / "build/runtime-inspection/comfyui-runtime-report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report), encoding="utf-8")
    return path


class IPAdapterReadinessStageTests(unittest.TestCase):
    def test_candidate_remains_disabled_when_not_configured(self):
        with tempfile.TemporaryDirectory() as folder:
            result = _ipadapter_multireference_readiness(Path(folder), SERVER)
        self.assertEqual(result["status"], "not_configured")
        self.assertFalse(result["generation_started"])
        self.assertFalse(result["workflow_submitted"])

    def test_invalid_candidate_json_is_blocked_without_server_access(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "workflows").mkdir()
            (root / "build").mkdir()
            (root / "workflows/ipadapter_multireference_still_api.json").write_text("{", encoding="utf-8")
            (root / "build/ipadapter_compatibility_review.json").write_text("{}", encoding="utf-8")
            result = _ipadapter_multireference_readiness(root, SERVER)
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["workflow_submitted"])


class SavedRuntimeInspectionTests(unittest.TestCase):
    def test_saved_inspection_requires_fresh_exact_endpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_runtime_report(root)
            self.assertEqual(_load_saved_runtime_inspection(root, SERVER)["status"], "fresh")
            self.assertEqual(_load_saved_runtime_inspection(root, "http://127.0.0.1:8189")["status"], "wrong_server")

    def test_saved_inspection_rejects_stale_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_runtime_report(root, inspected_at=(datetime.now(timezone.utc) - timedelta(hours=1)).isoformat())
            self.assertEqual(_load_saved_runtime_inspection(root, SERVER)["status"], "stale")

    def test_saved_inspection_rejects_future_timestamp(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_runtime_report(root, inspected_at=(datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat())
            self.assertEqual(_load_saved_runtime_inspection(root, SERVER)["status"], "stale")

    def test_saved_inspection_rejects_timezone_naive_timestamp(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_runtime_report(root, inspected_at="2026-12-29T12:00:00")
            self.assertEqual(_load_saved_runtime_inspection(root, SERVER)["status"], "invalid_timestamp")

    def test_saved_inspection_rejects_failed_or_unverified_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_runtime_report(root, status="error", runtime_verified=False)
            self.assertEqual(_load_saved_runtime_inspection(root, SERVER)["status"], "unverified")

    def test_saved_inspection_requires_model_inventory_object(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_runtime_report(root, reference_conditioning={"ipadapter": {"model_inventory": None}})
            self.assertEqual(_load_saved_runtime_inspection(root, SERVER)["status"], "incomplete")

    def test_malformed_report_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "build/runtime-inspection/comfyui-runtime-report.json"
            path.parent.mkdir(parents=True)
            path.write_text("{", encoding="utf-8")
            self.assertEqual(_load_saved_runtime_inspection(root, SERVER)["status"], "invalid")

    def test_stale_report_prevents_live_node_schema_probes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "workflows").mkdir()
            (root / "build").mkdir()
            (root / "workflows/ipadapter_multireference_still_api.json").write_text("{}", encoding="utf-8")
            (root / "build/ipadapter_compatibility_review.json").write_text("{}", encoding="utf-8")
            write_runtime_report(root, inspected_at=(datetime.now(timezone.utc) - timedelta(hours=1)).isoformat())
            with patch("production.pre_generation_readiness._optional_comfy_node_info") as probe:
                result = _ipadapter_multireference_readiness(root, SERVER)
            probe.assert_not_called()
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["workflow_submitted"])
        self.assertFalse(result["generation_started"])


if __name__ == "__main__":
    unittest.main()
