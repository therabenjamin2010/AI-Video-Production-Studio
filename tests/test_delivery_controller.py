import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.delivery_controller import run_delivery_controller


class DeliveryControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "build").mkdir()
        (self.root / "build/final_film.mp4").write_bytes(b"reviewed master")
        self.config_path = self.root / "delivery.json"
        self.config = {
            "project": {
                "project_id": "controller-test",
                "title": "Controller test",
                "required_roles": ["film_master", "provenance_record", "qc_report"],
            },
            "master_file": "build/final_film.mp4",
            "exports": {"profiles": []},
            "audio": {"timeline_file": None},
            "subtitles": {"source_file": None},
            "asset_metadata": {
                "film_master": {"license": "operator-confirmed", "source": "test fixture"},
                "provenance_record": {"license": "generated", "source": "controller"},
                "qc_report": {"license": "generated", "source": "controller"},
            },
        }
        self.write_config()

    def tearDown(self):
        self.temp.cleanup()

    def write_config(self):
        self.config_path.write_text(json.dumps(self.config), encoding="utf-8")

    def test_plan_only_does_not_run_external_media_tools(self):
        result = run_delivery_controller(self.config_path, self.root, plan_only=True)
        self.assertEqual(result["status"], "planned")
        self.assertFalse(result["publishing_performed"])
        self.assertTrue((self.root / "build/delivery_controller_report.json").is_file())

    def test_missing_master_fails_before_packaging(self):
        self.config["master_file"] = "build/not-created.mp4"
        self.write_config()
        with self.assertRaisesRegex(FileNotFoundError, "reviewed master film is missing"):
            run_delivery_controller(self.config_path, self.root)
        report = json.loads((self.root / "build/delivery_controller_report.json").read_text())
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["stages"][0]["stage"], "delivery_controller")

    @patch("production.delivery_controller.build_release_qc_report")
    def test_complete_controller_builds_manifest_qc_and_readiness(self, qc_builder):
        qc_builder.return_value = {
            "release_qc_status": "passed",
            "summary": {"asset_count": 3, "inspected_count": 1, "failed_count": 0, "warning_count": 0},
            "assets": [],
        }
        result = run_delivery_controller(self.config_path, self.root)
        self.assertEqual(result["status"], "ready_for_human_approval")
        self.assertFalse(result["release_approval_performed"])
        self.assertFalse(result["publishing_performed"])
        self.assertEqual(result["technical_qc_summary"]["failed_count"], 0)
        self.assertTrue((self.root / "build/delivery_manifest.json").is_file())
        self.assertTrue((self.root / "build/qc_report.json").is_file())
        self.assertTrue((self.root / "build/provenance.json").is_file())
        self.assertEqual(qc_builder.call_count, 1)
        manifest = json.loads((self.root / "build/delivery_manifest.json").read_text())
        qc_asset = next(x for x in manifest["assets"] if x["role"] == "qc_report")
        self.assertTrue(qc_asset["sha256"])
        self.assertEqual(manifest["release_status"], "ready_for_human_release_approval")

    def test_unsafe_config_path_is_rejected(self):
        with tempfile.TemporaryDirectory() as outside:
            external_config = Path(outside) / "delivery.json"
            external_config.write_text(json.dumps(self.config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "escapes project root"):
                run_delivery_controller(external_config, self.root, plan_only=True)


if __name__ == "__main__":
    unittest.main()
