import tempfile
import unittest
from pathlib import Path
from generation.video_asset_bridge import localize_video_manifest


class VideoAssetBridgeTests(unittest.TestCase):
    def test_mock_manifest_localizes_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = localize_video_manifest({"results": [
                {"job_id": "video-1", "status": "simulated", "output_uri": None}]},
                "http://127.0.0.1:8188", Path(tmp))
        self.assertEqual(result["asset_localization"]["downloaded_count"], 0)
        self.assertEqual(result["results"][0]["status"], "simulated")

    def test_local_video_file_is_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.mp4"
            source.write_bytes(b"video")
            result = localize_video_manifest({"results": [
                {"job_id": "video-1", "status": "succeeded", "output_uri": str(source)}]},
                "http://127.0.0.1:8188", Path(tmp) / "out")
        self.assertTrue(result["results"][0]["downloaded_locally"])
        self.assertEqual(result["asset_localization"]["downloaded_count"], 1)

    def test_downloads_comfyui_video_to_project_storage(self):
        from unittest.mock import patch, Mock
        from urllib.parse import urlencode
        with tempfile.TemporaryDirectory() as tmp:
            uri = "http://127.0.0.1:8188/view?" + urlencode({
                "filename": "clip.mp4", "subfolder": "clips", "type": "output"
            })
            response = Mock()
            response.__enter__ = Mock(return_value=response)
            response.__exit__ = Mock(return_value=False)
            response.read.return_value = b"video-bytes"
            with patch("generation.video_asset_bridge.urllib.request.urlopen", return_value=response):
                result = localize_video_manifest({"results": [
                    {"job_id": "video-1", "status": "succeeded", "output_uri": uri}
                ]}, "http://127.0.0.1:8188", Path(tmp) / "assets")
            asset = result["asset_localization"]["assets"][0]
            saved = Path(asset["path"])
            self.assertTrue(saved.is_file())
            self.assertEqual(saved.read_bytes(), b"video-bytes")
            self.assertEqual(asset["size_bytes"], 11)
            self.assertEqual(result["results"][0]["source_uri"], uri)

    def test_rejects_remote_output_from_another_origin(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "configured ComfyUI"):
                localize_video_manifest({"results": [
                    {"job_id": "video-1", "status": "succeeded",
                     "output_uri": "https://example.com/video.mp4"}]},
                    "http://127.0.0.1:8188", Path(tmp))


if __name__ == "__main__":
    unittest.main()
