import unittest
from unittest.mock import patch

from production.threejs_preflight import build_preflight


class ThreeJsPreflightTests(unittest.TestCase):
    def test_skips_when_no_shots_are_routed_to_threejs(self):
        result = build_preflight({"backend": "comfyui-workflow", "route_decisions": [
            {"shot_id": "wan-1", "execution_engine": "wan"}]})
        self.assertEqual(result["status"], "skipped")
        self.assertFalse(result["execution_started"])

    def test_skips_mock_backend_even_when_plan_contains_threejs_shots(self):
        result = build_preflight({"backend": "mock", "route_decisions": [
            {"shot_id": "three-1", "execution_engine": "threejs"}]})
        self.assertEqual(result["status"], "skipped")

    @patch("production.threejs_preflight.inspect_threejs_runtime")
    def test_blocks_real_threejs_route_when_host_dependencies_are_missing(self, inspect):
        inspect.return_value = {"ready": False, "playwright_python": True,
                                "chromium_browser": False, "ffmpeg": True, "h264_encoder": True,
                                "downloads_started": False}
        result = build_preflight({"backend": "comfyui-workflow", "route_decisions": [
            {"shot_id": "three-1", "execution_engine": "threejs"}]})
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["threejs_shot_ids"], ["three-1"])
        self.assertFalse(result["runtime"]["downloads_started"])

    @patch("production.threejs_preflight.inspect_threejs_runtime")
    def test_accepts_ready_threejs_runtime(self, inspect):
        inspect.return_value = {"ready": True, "playwright_python": True,
                                "chromium_browser": True, "ffmpeg": True, "h264_encoder": True,
                                "downloads_started": False}
        result = build_preflight({"backend": "comfyui-workflow", "route_decisions": [
            {"shot_id": "three-1", "execution_engine": "threejs"}]})
        self.assertEqual(result["status"], "ready")


if __name__ == "__main__":
    unittest.main()
