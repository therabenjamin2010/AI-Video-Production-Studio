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

    def test_rejects_remote_output_from_another_origin(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "configured ComfyUI"):
                localize_video_manifest({"results": [
                    {"job_id": "video-1", "status": "succeeded",
                     "output_uri": "https://example.com/video.mp4"}]},
                    "http://127.0.0.1:8188", Path(tmp))


if __name__ == "__main__":
    unittest.main()
