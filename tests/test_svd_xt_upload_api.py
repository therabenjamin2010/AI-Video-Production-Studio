import base64
import hashlib
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from io import BytesIO

from studio_ui.server import make_handler


class SVDXTUploadAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.root, ""))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/api/generation/import-svd-xt-upload"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    @staticmethod
    def evidence_zip():
        video = bytes([0, 0, 0, 28]) + b"ftypisom" + b"valid-test-video"
        report = {
            "status": "inference_completed_visual_review_required",
            "model_id": "stabilityai/stable-video-diffusion-img2vid-xt-1-1",
            "video": {
                "bytes": len(video), "sha256": hashlib.sha256(video).hexdigest(),
                "frames": 25, "fps": 7, "width": 1024, "height": 576
            }
        }
        bundle_io = BytesIO()
        with zipfile.ZipFile(bundle_io, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr("svd_xt_reference_25frames.mp4", video)
        evidence_io = BytesIO()
        with zipfile.ZipFile(evidence_io, "w", zipfile.ZIP_DEFLATED) as evidence:
            evidence.writestr("svd_xt_pilot_report.json", json.dumps(report))
            evidence.writestr("svd_xt_reference_pilot_bundle.zip", bundle_io.getvalue())
        return evidence_io.getvalue(), video

    def post(self, payload):
        request = urllib.request.Request(
            self.url, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_upload_endpoint_verifies_and_imports_evidence_zip(self):
        archive, video = self.evidence_zip()
        status, result = self.post({
            "artifact_base64": base64.b64encode(archive).decode("ascii"),
            "project_id": "film-1", "scene_id": "scene-1", "shot_id": "shot-1"
        })
        self.assertEqual(status, 200, result)
        imported = self.root / result["video_file"]
        self.assertEqual(imported.read_bytes(), video)
        self.assertEqual(result["status"], "imported_for_review")

    def test_upload_endpoint_rejects_invalid_base64(self):
        status, result = self.post({
            "artifact_base64": "not base64!", "project_id": "film",
            "scene_id": "scene", "shot_id": "shot"
        })
        self.assertEqual(status, 400)
        self.assertIn("base64", result["error"].lower())

    def test_upload_endpoint_rejects_unsafe_outer_archive(self):
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as evidence:
            evidence.writestr("../escape.txt", "bad")
            evidence.writestr("svd_xt_pilot_report.json", "{}")
            evidence.writestr("svd_xt_reference_pilot_bundle.zip", b"not-a-bundle")
        status, result = self.post({
            "artifact_base64": base64.b64encode(archive.getvalue()).decode("ascii"),
            "project_id": "film", "scene_id": "scene", "shot_id": "shot"
        })
        self.assertEqual(status, 400)
        self.assertIn("unsafe", result["error"].lower())


if __name__ == "__main__":
    unittest.main()
