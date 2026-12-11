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

    @patch("production.delivery_controller.inspect_srt", return_value={"status": "inspected", "cue_count": 2, "issues": []})
    @patch("production.delivery_controller.render_timeline")
    @patch("production.delivery_controller.render_exports")
    @patch("production.delivery_controller.build_release_qc_report")
    def test_full_delivery_to_named_human_release_approval(self, qc_builder, exports, audio, subtitles):
        from production.release_gate import prepare_release_approval, confirm_release

        # Small deterministic files stand in for media-tool outputs; orchestration,
        # manifests, SHA-256 checks, QC gate and human approval run for real.
        (self.root / "build/audio-timeline.json").write_text(json.dumps({"events": []}), encoding="utf-8")
        (self.root / "build/source.srt").write_text(
            "1\\n00:00:00,000 --> 00:00:01,000\\nTest caption\\n\\n"
            "2\\n00:00:01,000 --> 00:00:02,000\\nSecond caption\\n", encoding="utf-8")
        self.config["exports"] = {"profiles": ["landscape_1080p", "vertical_1080p", "square_1080p"]}
        self.config["audio"] = {"timeline_file": "build/audio-timeline.json"}
        self.config["subtitles"] = {"source_file": "build/source.srt"}
        roles = ["film_master", "landscape_export", "vertical_export", "square_export",
                 "final_audio_mix", "subtitle_file", "provenance_record", "qc_report"]
        self.config["project"]["required_roles"] = roles
        self.config["asset_metadata"] = {
            role: {"license": "test-fixture", "source": "automated integration test"}
            for role in roles
        }
        self.write_config()

        def fake_exports(master, output_dir, profiles, ffmpeg, fit, ffprobe):
            output_dir.mkdir(parents=True, exist_ok=True)
            items = []
            for profile in profiles:
                output = output_dir / f"{profile}.mp4"
                output.write_bytes(("fixture-" + profile).encode())
                items.append({"profile": profile, "output": str(output),
                              "verification": {"width": 1, "height": 1}})
            return {"status": "rendered", "exports": items}

        def fake_audio(timeline, output, ffmpeg, duck_music=True, strict_assets=True):
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"fixture-audio")
            return {"size_bytes": output.stat().st_size, "warnings": []}

        exports.side_effect = fake_exports
        audio.side_effect = fake_audio
        qc_builder.return_value = {
            "release_qc_status": "passed",
            "summary": {"asset_count": 8, "inspected_count": 8, "failed_count": 0, "warning_count": 0},
            "assets": [],
        }

        result = run_delivery_controller(self.config_path, self.root)
        self.assertEqual(result["status"], "ready_for_human_approval")
        self.assertEqual(result["technical_qc_summary"]["failed_count"], 0)
        self.assertEqual(len(result["outputs"]["exports"]), 3)
        self.assertIn("final_audio_mix", result["outputs"])
        self.assertIn("subtitle_file", result["outputs"])

        approval = prepare_release_approval(self.root, "Integration Reviewer", "integration-release")
        confirmed = confirm_release(self.root, approval["approval_file"], "Integration Reviewer")
        self.assertEqual(confirmed["status"], "human_approved_ready")
        release = json.loads((self.root / "build/release_record.json").read_text())
        self.assertFalse(release["publishing_performed"])
        self.assertTrue((self.root / "approvals/releases/consumed/integration-release.json").is_file())

    def test_unsafe_config_path_is_rejected(self):
        with tempfile.TemporaryDirectory() as outside:
            external_config = Path(outside) / "delivery.json"
            external_config.write_text(json.dumps(self.config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "escapes project root"):
                run_delivery_controller(external_config, self.root, plan_only=True)


if __name__ == "__main__":
    unittest.main()
