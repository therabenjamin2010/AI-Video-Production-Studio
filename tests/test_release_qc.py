import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from quality.release_qc import build_release_qc_report


class ReleaseQCTests(unittest.TestCase):
    @patch("quality.release_qc.inspect_export", return_value={"width": 1080, "height": 1920, "frame_rate": "30/1"})
    @patch("quality.release_qc.inspect_video", return_value={"status": "inspected", "issues": []})
    @patch("quality.release_qc.inspect_audio", return_value={"status": "inspected", "issues": []})
    @patch("quality.release_qc.inspect_srt", return_value={"status": "inspected", "cue_count": 3, "issues": []})
    def test_routes_standard_roles_to_matching_qc(self, subtitle, audio, video, export):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("master.mp4", "landscape.mp4", "vertical.mp4", "square.mp4", "mix.wav", "captions.srt"):
                (Path(tmp) / name).write_bytes(b"asset")
            manifest = {"project": {"project_id": "film"}, "assets": [
                {"asset_id": "m", "role": "film_master", "path": "master.mp4"},
                {"asset_id": "l", "role": "landscape_export", "path": "landscape.mp4"},
                {"asset_id": "v", "role": "vertical_export", "path": "vertical.mp4"},
                {"asset_id": "s", "role": "square_export", "path": "square.mp4"},
                {"asset_id": "a", "role": "final_audio_mix", "path": "mix.wav"},
                {"asset_id": "c", "role": "subtitle_file", "path": "captions.srt"}]}
            report = build_release_qc_report(manifest, tmp)
        self.assertEqual(report["release_qc_status"], "passed")
        self.assertEqual(report["summary"]["inspected_count"], 6)
        self.assertEqual(export.call_count, 3)
        self.assertEqual(video.call_count, 1)
        audio.assert_called_once()
        subtitle.assert_called_once()

    def test_external_path_is_blocked_before_inspection(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            external = Path(outside) / "outside.mp4"
            external.write_bytes(b"private")
            report = build_release_qc_report({"assets": [
                {"asset_id": "bad", "role": "film_master", "path": str(external)}]}, tmp)
        self.assertEqual(report["release_qc_status"], "failed")
        self.assertEqual(report["assets"][0]["issues"][0]["code"], "asset_path_outside_project")

    def test_missing_required_media_file_fails_qc(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = build_release_qc_report({"assets": [
                {"asset_id": "missing", "role": "subtitle_file", "path": "missing.srt"}]}, tmp)
        self.assertEqual(report["release_qc_status"], "failed")
        self.assertEqual(report["assets"][0]["issues"][0]["code"], "asset_file_missing")


    def test_qc_report_role_is_excluded_from_self_inspection(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = build_release_qc_report({"assets": [
                {"asset_id": "qc", "role": "qc_report", "path": "build/qc_report.json"}]}, tmp)
        self.assertEqual(report["release_qc_status"], "passed")
        self.assertEqual(report["assets"][0]["status"], "not_applicable")

if __name__ == "__main__":
    unittest.main()
