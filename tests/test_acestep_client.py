import json
import unittest
from unittest.mock import patch, Mock

from audio.acestep_client import ACEStepClient


class ACEStepClientTests(unittest.TestCase):
    def test_health_uses_json_endpoint(self):
        response = Mock()
        response.read.return_value = b'{"data":{"status":"ok"}}'
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with patch("audio.acestep_client.urlopen", return_value=response) as open_url:
            result = ACEStepClient().health()
        self.assertEqual(result["data"]["status"], "ok")
        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:8001/health")

    def test_authorization_header_is_forwarded(self):
        response = Mock()
        response.read.return_value = b'{}'
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with patch("audio.acestep_client.urlopen", return_value=response) as open_url:
            ACEStepClient(authorization="Bearer test-token").models()
        self.assertEqual(open_url.call_args.args[0].get_header("Authorization"), "Bearer test-token")

    def test_model_initialization_requires_explicit_download_approval(self):
        with self.assertRaises(PermissionError):
            ACEStepClient().initialize_model("acestep-v15-turbo")

    def test_model_initialization_posts_documented_payload_after_approval(self):
        response = Mock()
        response.read.return_value = b'{"ok":true}'
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with patch("audio.acestep_client.urlopen", return_value=response) as open_url:
            result = ACEStepClient().initialize_model(
                "acestep-v15-turbo", allow_model_download=True, init_llm=False
            )
        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:8001/v1/init")
        self.assertEqual(json.loads(request.data), {
            "model": "acestep-v15-turbo", "slot": 1, "init_llm": False
        })
        self.assertTrue(result["ok"])

    def test_rejects_non_http_url(self):
        with self.assertRaisesRegex(ValueError, "http"):
            ACEStepClient("ftp://example.com")

if __name__ == "__main__":
    unittest.main()
