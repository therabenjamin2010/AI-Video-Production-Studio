import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from production.cloud_control_plane import (
    DEFAULT_CONFIG, build_cloud_control_snapshot, load_cloud_config, save_cloud_config,
)


class CloudControlPlaneTests(unittest.TestCase):
    def test_snapshot_is_read_only_and_keeps_zero_budget(self):
        with TemporaryDirectory() as tmp, patch.dict("os.environ", {}, clear=True):
            root = Path(tmp) / "studio"
            root.mkdir()
            snapshot = build_cloud_control_snapshot(root)
            self.assertEqual(snapshot["operating_mode"], "hybrid")
            self.assertEqual(snapshot["budget_policy"]["monthly_compute_budget_usd"], 0)
            self.assertFalse(snapshot["budget_policy"]["paid_compute_authorized"])
            self.assertFalse(snapshot["safety"]["provisioning_performed"])
            self.assertFalse((root / "studio_storage").exists())

    def test_save_plan_cannot_enable_paid_compute(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            submitted = json.loads(json.dumps(DEFAULT_CONFIG))
            submitted["budget_policy"]["paid_compute_authorized"] = True
            submitted["budget_policy"]["monthly_compute_budget_usd"] = 500
            result = save_cloud_config(root, submitted)
            self.assertFalse(result["config"]["budget_policy"]["paid_compute_authorized"])
            self.assertEqual(result["config"]["budget_policy"]["monthly_compute_budget_usd"], 0)
            self.assertTrue(load_cloud_config(root)["saved"])

    def test_rejects_unknown_gpu_profile(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                save_cloud_config(Path(tmp), {"provider": {"gpu_profile": "unlisted_gpu"}})

    def test_rejects_non_object_provider_configuration(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                save_cloud_config(Path(tmp), {"provider": "runpod"})

    def test_inspects_missing_external_storage_without_creating_it(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "studio"
            root.mkdir()
            external = Path(tmp) / "not-created"
            with patch.dict("os.environ", {"STUDIO_STORAGE_ROOT": str(external)}):
                snapshot = build_cloud_control_snapshot(root)
            self.assertFalse(snapshot["storage"]["root"]["exists"])
            self.assertFalse(external.exists())

    def test_snapshot_reports_present_storage_and_capacity(self):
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
