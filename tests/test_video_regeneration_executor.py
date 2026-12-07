import json
import tempfile
import unittest
from pathlib import Path

from generation.video import VideoGenerationResult
from quality.video_regeneration_executor import execute_approved_video_regeneration


class FakeVideoAdapter:
    name = "comfyui-workflow"
    def __init__(self): self.request = None
    def generate(self, request):
        self.request = request
        return VideoGenerationResult(request.job_id, self.name, "succeeded",
            "http://127.0.0.1:8188/view?filename=retry.mp4", "local-video-model", "ok")


class VideoRegenerationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "build").mkdir()
        (self.root / "refs").mkdir()
        (self.root / "refs/keyframe.png").write_bytes(b"approved-keyframe")
        (self.root / "workflow.json").write_text(json.dumps({
            "model_name": "wan-local", "workflow": {"1": {"inputs": {"text": "x"}}},
            "bindings": {"prompt": "1.inputs.text"}}))
        self.approval = self.root / "approvals/video.json"
        self.approval.parent.mkdir()
        self.approval.write_text(json.dumps({
            "approval_id": "retry-1", "approved": True, "reviewer": "Editor",
            "execution_status": "approved_not_executed",
            "original_request": {"job_id": "video-shot-1", "project_id": "film",
                "scene_id": "scene-1", "shot_id": "shot-1", "prompt": "original action",
                "negative_prompt": "flicker", "duration_seconds": 4, "width": 832,
                "height": 480, "fps": 24, "seed": 77, "reference_asset_ids": ["hero"],
                "reference_image_filename": "hero.png",
                "approved_keyframe_file": "refs/keyframe.png",
                "workflow_template_file": "workflow.json", "model_name": "wan-local"}}))

    def tearDown(self): self.tmp.cleanup()

    def localize(self, manifest, server, output_dir, timeout=300):
        output_dir.mkdir(parents=True, exist_ok=True)
        clip = output_dir / "retry.mp4"
        clip.write_bytes(b"video-bytes")
        result = dict(manifest["results"][0], output_uri=str(clip), downloaded_locally=True)
        return {"results": [result]}

    def inspect(self, path, ffprobe="ffprobe"):
        return {"status": "inspected", "path": str(path), "issues": []}

    def upload(self, path, filename, server, timeout):
        self.assertTrue(Path(path).is_file())
        self.assertEqual(filename, "hero.png")
        return filename

    def test_executes_with_original_settings_and_keeps_keyframe(self):
        adapter = FakeVideoAdapter()
        result = execute_approved_video_regeneration(self.root, "approvals/video.json",
            "http://127.0.0.1:8188", adapter=adapter, localizer=self.localize, inspector=self.inspect, uploader=self.upload)
        self.assertEqual(adapter.request.seed, 77)
        self.assertEqual(adapter.request.duration_seconds, 4)
        self.assertEqual(adapter.request.reference_image_filename, "hero.png")
        self.assertEqual(adapter.request.prompt, "original action")
        self.assertTrue((self.root / "refs/keyframe.png").is_file())
        self.assertEqual(result["execution_status"], "executed_pending_human_review")
        saved = json.loads(self.approval.read_text())
        self.assertEqual(saved["execution_status"], "executed_pending_human_review")
        self.assertEqual(json.loads((self.root / "build/video_regeneration_results.json").read_text())["results"][0]["human_review_status"], "pending")

    def test_uses_only_explicitly_approved_revised_prompt(self):
        doc = json.loads(self.approval.read_text())
        doc["revised_prompt"] = "approved revised action"
        self.approval.write_text(json.dumps(doc))
        adapter = FakeVideoAdapter()
        execute_approved_video_regeneration(self.root, "approvals/video.json",
            "http://127.0.0.1:8188", adapter=adapter, localizer=self.localize, inspector=self.inspect, uploader=self.upload)
        self.assertEqual(adapter.request.prompt, "approved revised action")
        self.assertEqual(adapter.request.negative_prompt, "flicker")

    def test_approval_is_one_use(self):
        execute_approved_video_regeneration(self.root, "approvals/video.json",
            "http://127.0.0.1:8188", adapter=FakeVideoAdapter(),
            localizer=self.localize, inspector=self.inspect, uploader=self.upload)
        with self.assertRaisesRegex(ValueError, "already been consumed"):
            execute_approved_video_regeneration(self.root, "approvals/video.json",
                "http://127.0.0.1:8188", adapter=FakeVideoAdapter(),
                localizer=self.localize, inspector=self.inspect)

    def test_changed_keyframe_invalidates_approval(self):
        doc = json.loads(self.approval.read_text())
        import hashlib
        doc["original_request"]["approved_keyframe_sha256"] = hashlib.sha256(b"not-the-keyframe").hexdigest()
        self.approval.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "keyframe changed"):
            execute_approved_video_regeneration(self.root, "approvals/video.json",
                "http://127.0.0.1:8188", adapter=FakeVideoAdapter())

    def test_rejects_unsafe_paths_and_mock_backend(self):
        doc = json.loads(self.approval.read_text())
        doc["original_request"]["approved_keyframe_file"] = "../outside.png"
        self.approval.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "inside"):
            execute_approved_video_regeneration(self.root, "approvals/video.json",
                "http://127.0.0.1:8188", adapter=FakeVideoAdapter())
        doc["original_request"]["approved_keyframe_file"] = "refs/keyframe.png"
        self.approval.write_text(json.dumps(doc))
        class Mock:
            name = "mock"
        with self.assertRaisesRegex(ValueError, "real ComfyUI"):
            execute_approved_video_regeneration(self.root, "approvals/video.json",
                "http://127.0.0.1:8188", adapter=Mock())


    def test_comfyui_keyframe_upload_builds_multipart_input_request(self):
        import io
        from unittest.mock import patch
        from quality.video_regeneration_executor import _upload_approved_keyframe
        captured = {}
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return b'{"name":"hero.png","subfolder":""}'
        def open_request(request, timeout):
            captured["url"] = request.full_url
            captured["body"] = request.data
            captured["headers"] = request.headers
            return Response()
        with patch("quality.video_regeneration_executor.urllib.request.urlopen", side_effect=open_request):
            name = _upload_approved_keyframe(self.root / "refs/keyframe.png",
                "hero.png", "http://127.0.0.1:8188", 30)
        self.assertEqual(name, "hero.png")
        self.assertIn(b"filename=\"hero.png\"", captured["body"])
        self.assertIn(b"\r\n", captured["body"])
        self.assertIn(b"name=\"type\"", captured["body"])
        self.assertIn(b"input", captured["body"])


if __name__ == "__main__":
    unittest.main()
