import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.cloud_job_dispatch import CloudDispatchBlocked, dispatch_remote_job, prepare_remote_dispatch
from production.runpod_v2 import inspect_account, inspect_workers, inspect_volumes, inspect_gpu_catalog, RunpodReadOnlyError


class RunpodV2AdapterTests(unittest.TestCase):
    def test_missing_key_blocks_api_calls(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RunpodReadOnlyError, "not configured"):
                inspect_account()

    def test_api_calls_are_get_only_and_key_is_header(self):
        import production.runpod_v2 as api
        captured = {}
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def geturl(self): return "https://api.runpod.io/v2/pods"
            def read(self, size): return b'{"pods":[]}'
        def fake_open(req, timeout):
            captured["method"] = req.get_method()
            captured["url"] = req.full_url
            captured["authorization"] = req.get_header("Authorization")
            return Response()
        with patch.object(api.urllib.request, "urlopen", fake_open):
            self.assertEqual(api._get("/pods", "test-secret"), {"pods": []})
        self.assertEqual(captured["method"], "GET")
        self.assertNotIn("test-secret", captured["url"])
        self.assertEqual(captured["authorization"], "Bearer test-secret")

    def test_safe_worker_volume_gpu_projection(self):
        import production.runpod_v2 as api
        responses = {
            "/pods": {"pods": [{"id":"p1","name":"worker","status":"RUNNING","cost":0.2,
                "gpu":{"id":"L40S","count":1,"memory":48},"mounts":{"persistent":{"size":100,"path":"/workspace"}},
                "actions":["stop","terminate"]}]},
            "/network-volumes": {"networkVolumes":[{"id":"v1","name":"assets","size":1100,"dataCenter":"US-KS-2","type":"HIGH_PERFORMANCE"}]},
            "/catalog/gpus": {"gpus":[{"id":"L40S","name":"L40S","memory":48,"availability":"HIGH","price":{"secure":1.2}}]},
        }
        with patch.object(api, "_get", side_effect=lambda path, api_key=None: responses[path]):
            workers=inspect_workers("x");volumes=inspect_volumes("x");gpus=inspect_gpu_catalog("x")
        self.assertEqual(workers[0]["control_mode"],"read_only")
        self.assertEqual(volumes[0]["size_gb"],1100)
        self.assertEqual(gpus[0]["secure_usd_per_hour"],1.2)


class CloudDispatchLockTests(unittest.TestCase):
    def test_dispatch_is_persisted_but_never_submitted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            result=prepare_remote_dispatch(root,{"project_id":"film1","job_id":"shot01","engine":"wan"})
            self.assertEqual(result["status"],"blocked_by_zero_budget")
            self.assertFalse(result["job"]["execution_submitted"])
            saved=json.loads((root/result["manifest"]).read_text())
            self.assertFalse(saved["safety"]["gpu_job_submitted"])

    def test_dispatch_mutation_is_hard_locked(self):
        with self.assertRaises(CloudDispatchBlocked):
            dispatch_remote_job("anything")


if __name__ == "__main__":
    unittest.main()
