import json
import unittest
from pathlib import Path
from unittest.mock import patch

from production.cloud_control_plane import (
    DEFAULT_CONFIG, build_cloud_control_snapshot, load_cloud_config, save_cloud_config,
)


class CloudControlPlaneTests(unittest.TestCase):
    def test_snapshot_is_read_only_and_keeps_zero_budget(self):
        with patch.dict("os.environ", {}, clear=True):
            snapshot = build_cloud_control_snapshot(Path(self._testMethodName))
        self.assertEqual(snapshot["operating_mode"], "hybrid")
        self.assertEqual(snapshot["budget_policy"]["monthly_compute_budget_usd"], 0)
        self.assertFalse(snapshot["budget_policy"]["paid_compute_authorized"])
        self.assertFalse(snapshot["safety"]["provisioning_performed"])

    def test_save_plan_cannot_enable_paid_compute(self):
        with self.subTest("paid flags are forced off"):
            with patch("production.cloud_control_plane._safe_config_path") as safe_path:
                from tempfile import TemporaryDirectory
                with TemporaryDirectory() as tmp:
                    target = Path(tmp) / "build" / "cloud-control-plane.json"
                    target.parent.mkdir(parents=True)
                    safe_path.return_value = target
                    submitted = json.loads(json.dumps(DEFAULT_CONFIG))
                    submitted["budget_policy"]["paid_compute_authorized"] = True
                    submitted["budget_policy"]["monthly_compute_budget_usd"] = 500
                    result = save_cloud_config(Path(tmp), submitted)
                    self.assertFalse(result["config"]["budget_policy"]["paid_compute_authorized"])
                    self.assertEqual(result["config"]["budget_policy"]["monthly_compute_budget_usd"], 0)
                    self.assertTrue(load_cloud_config(Path(tmp))["saved"])

    def test_rejects_unknown_gpu_profile(self):
        with self.assertRaises(ValueError):
            save_cloud_config(Path("."), {"provider": {"gpu_profile": "unlisted_gpu"}})

    def test_inspects_missing_external_storage_without_creating_it(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "studio"
            root.mkdir()
            external = Path(tmp) / "not-created"
            with patch.dict("os.environ", {"STUDIO_STORAGE_ROOT": str(external)}):
                snapshot = build_cloud_control_snapshot(root)
            self.assertFalse(snapshot["storage"]["root"]["exists"])
            self.assertFalse(external.exists())

    def test_snapshot_reports_present_storage_and_capacity(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "studio"
            storage = Path(tmp) / "persistent"
            root.mkdir()
            storage.mkdir()
            (storage / "models").mkdir()
            with patch.dict("os.environ", {"STUDIO_STORAGE_ROOT": str(storage)}):
                snapshot = build_cloud_control_snapshot(root)
            self.assertTrue(snapshot["storage"]["root"]["exists"])
            self.assertEqual(snapshot["storage"]["configured_directories_present"], 1)
            self.assertEqual(snapshot["storage"]["planned_capacity_gb"], 1100)


if __name__ == "__main__":
    unittest.main()
