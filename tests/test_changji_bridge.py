import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from production.changji_bridge import ChangJiClient, ChangJiError


class Handler(BaseHTTPRequestHandler):
    calls = []

    def log_message(self, *_args):
        pass

    def _reply(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.calls.append(("GET", self.path, None))
        self._reply({"ok": True, "ready": True})

    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(size) or b"{}")
        self.calls.append(("POST", self.path, payload))
        self._reply({"started": True, "root": payload.get("path", "")})


class ChangJiBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.client = ChangJiClient(f"http://127.0.0.1:{cls.server.server_port}")

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()

    def setUp(self):
        Handler.calls.clear()

    def test_health_check(self):
        self.assertTrue(self.client.health()["ready"])

    def test_create_project_uses_documented_route_and_fields(self):
        result = self.client.create_project("/tmp/demo", "Demo")
        self.assertEqual(result["root"], "/tmp/demo")
        method, path, body = Handler.calls[0]
        self.assertEqual((method, path), ("POST", "/api/new"))
        self.assertEqual(body["style_line"], "realistic")

    def test_story_and_screenplay_stages(self):
        self.client.set_premise("/tmp/demo", "A lost traveller finds home.")
        self.client.understand_story("/tmp/demo")
        self.client.write_missing_scripts("/tmp/demo")
        self.client.plan_missing_shots("/tmp/demo")
        self.assertEqual([call[1] for call in Handler.calls], [
            "/api/project/premise", "/api/story/understand",
            "/api/script/all", "/api/plan/all",
        ])

    def test_reads_episode_screenplay(self):
        self.client.get_script("/tmp/demo", "ep01")
        self.assertEqual(Handler.calls[0][1].split("?")[0], "/api/script")
        self.assertIn("episode_id=ep01", Handler.calls[0][1])

    def test_outline_and_export_read_routes(self):
        self.client.create_story_outline("/tmp/demo", "A traveller finds home", chapters=2)
        self.client.get_project("/tmp/demo")
        self.client.get_story("/tmp/demo")
        self.client.get_shots("/tmp/demo", "ep01")
        self.client.writing_status("/tmp/demo")
        self.assertEqual([call[1].split("?")[0] for call in Handler.calls], [
            "/api/story/outline", "/api/project", "/api/story",
            "/api/shots", "/api/script/series",
        ])
        self.assertEqual(Handler.calls[0][2]["chapters"], 2)
        self.assertIn("path=%2Ftmp%2Fdemo", Handler.calls[1][1])

    def test_outline_rejects_invalid_chapter_count(self):
        with self.assertRaises(ValueError):
            self.client.create_story_outline("/tmp/demo", chapters=41)

    def test_requires_valid_service_url(self):
        with self.assertRaises(ChangJiError):
            ChangJiClient("")

    def test_rejects_empty_premise(self):
        with self.assertRaises(ValueError):
            self.client.set_premise("/tmp/demo", "  ")


if __name__ == "__main__":
    unittest.main()
