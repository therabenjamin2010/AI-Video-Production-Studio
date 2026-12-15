import tempfile
import unittest
import zipfile
from pathlib import Path

from production.kaggle_video_batch_runner import preflight_workflow, _safe_extract


class KaggleVideoBatchRunnerTests(unittest.TestCase):
    def test_preflight_accepts_installed_node_and_required_inputs(self):
        workflow = {"1": {"class_type": "LoadImage", "inputs": {"image": "reference.png"}}}
        job = {"model_requirements": []}
        object_info = {"LoadImage": {"input": {"required": {"image": [["reference.png"]]}}}}
        report = preflight_workflow(workflow, job, object_info)
        self.assertTrue(report["passed"])
        self.assertEqual(report["checked_node_count"], 1)

    def test_preflight_normalizes_legacy_savevideo_format_codec(self):
        workflow = {"50": {"class_type": "SaveVideo", "inputs": {
            "filename_prefix": "video/test", "format": "auto",
            "format.codec": "auto", "codec": "auto", "video": ["49", 0]
        }}}
        object_info = {"SaveVideo": {"input": {"required": {
            "filename_prefix": ["STRING"], "format": [["auto", "mp4"]],
            "codec": [["auto", "h264"]], "video": ["VIDEO"]
        }}}}
        report = preflight_workflow(workflow, {"model_requirements": []}, object_info)
        self.assertTrue(report["passed"], report["errors"])
        self.assertNotIn("format.codec", workflow["50"]["inputs"])

    def test_preflight_maps_legacy_codec_when_modern_codec_input_is_absent(self):
        workflow = {"50": {"class_type": "SaveVideo", "inputs": {
            "filename_prefix": "video/test", "format": "auto",
            "format.codec": "h264", "video": ["49", 0]
        }}}
        object_info = {"SaveVideo": {"input": {"required": {
            "filename_prefix": ["STRING"], "format": [["auto", "mp4"]],
            "codec": [["auto", "h264"]], "video": ["VIDEO"]
        }}}}
        report = preflight_workflow(workflow, {"model_requirements": []}, object_info)
        self.assertTrue(report["passed"], report["errors"])
        self.assertEqual(workflow["50"]["inputs"]["codec"], "h264")
        self.assertNotIn("format.codec", workflow["50"]["inputs"])

    def test_preflight_drops_legacy_codec_only_when_live_schema_has_no_codec(self):
        workflow = {"50": {"class_type": "SaveVideo", "inputs": {
            "filename_prefix": "video/test", "format": "auto",
            "format.codec": "auto", "video": ["49", 0]
        }}}
        object_info = {"SaveVideo": {"input": {"required": {
            "filename_prefix": ["STRING"], "format": [["auto", "mp4"]],
            "video": ["VIDEO"]
        }}}}
        report = preflight_workflow(workflow, {"model_requirements": []}, object_info)
        self.assertTrue(report["passed"], report["errors"])
        self.assertNotIn("format.codec", workflow["50"]["inputs"])

    def test_preflight_rejects_missing_custom_node(self):
        workflow = {"1": {"class_type": "CustomVideoNode", "inputs": {}}}
        report = preflight_workflow(workflow, {}, {})
        self.assertFalse(report["passed"])
        self.assertIn("unavailable ComfyUI node", report["errors"][0])

    def test_preflight_rejects_missing_model_from_live_selector(self):
        workflow = {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan.safetensors"}}}
        job = {"model_requirements": [{
            "node_class": "UNETLoader", "input": "unet_name", "value": "wan.safetensors"
        }]}
        object_info = {"UNETLoader": {"input": {
            "required": {"unet_name": [["other-model.safetensors"], {}]}
        }}}
        report = preflight_workflow(workflow, job, object_info)
        self.assertFalse(report["passed"])
        self.assertIn("Required model is not installed", report["errors"][0])


    def test_archive_extraction_rejects_backslash_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive_path = root / "unsafe.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("..\\escape.txt", "no")
            destination = root / "out"
            destination.mkdir()
            with zipfile.ZipFile(archive_path) as archive:
                with self.assertRaisesRegex(ValueError, "Unsafe path"):
                    _safe_extract(archive, destination)

    def test_archive_extraction_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive_path = root / "unsafe.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("../escape.txt", "no")
            destination = root / "out"
            destination.mkdir()
            with zipfile.ZipFile(archive_path) as archive:
                with self.assertRaisesRegex(ValueError, "Unsafe path"):
                    _safe_extract(archive, destination)
            self.assertFalse((root / "escape.txt").exists())


if __name__ == "__main__":
    unittest.main()
