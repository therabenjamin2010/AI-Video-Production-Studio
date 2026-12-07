import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.pre_generation_readiness import assess_pre_generation_readiness


class PreGenerationReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "build/smoke-tests").mkdir(parents=True)
        self.template = self.root / "build/workflow.json"
        self.template.write_text(json.dumps({"workflow": {"1": {}}, "profile": {}}))
        self.digest = hashlib.sha256(self.template.read_bytes()).hexdigest()
        self.validation = {"status": "passed", "summary": {}}
        self.matching = {"status": "compatible", "summary": {}}
        self.hardware = {"status": "measured_gpu_heuristic", "recommended_profile": {}}

    def tearDown(self):
        self.temp.cleanup()

    def assess(self, validation=None, matching=None, hardware=None):
        with patch("production.pre_generation_readiness.validate_comfyui_workflow",
                   return_value=validation or self.validation), \
             patch("production.pre_generation_readiness.match_workflow_models",
                   return_value=matching or self.matching), \
             patch("production.pre_generation_readiness.recommend_workflow_settings",
                   return_value=hardware or self.hardware):
            return assess_pre_generation_readiness(self.root, "build/workflow.json")

    def save_smoke(self, status="smoke_test_passed", digest=None, path="build/workflow.json"):
        report = {"engine": "comfyui-video", "status": status,
                  "workflow_template_path": path, "workflow_template_sha256": digest or self.digest,
                  "model_path": "models/wan.safetensors", "runtime_verified": status == "smoke_test_passed",
                  "completed_at": "2026-12-07T10:00:00+00:00", "output_path": "build/smoke-tests/clip.mp4"}
        (self.root / "build/smoke-tests/comfyui-video-test.json").write_text(json.dumps(report))

    def test_clean_checks_without_smoke_test_are_ready_for_smoke_test(self):
        result = self.assess()
        self.assertEqual(result["status"], "ready_for_smoke_test")
        self.assertEqual(result["stages"]["video_smoke_test"]["status"], "not_tested")
        self.assertFalse(result["generation_started"])

    def test_exact_revision_successful_smoke_test_passes(self):
        self.save_smoke()
        result = self.assess()
        self.assertEqual(result["status"], "smoke_test_passed")
        self.assertTrue(result["runtime_verified"])

    def test_successful_smoke_test_can_verify_unknown_gpu_runtime(self):
        self.save_smoke()
        result = self.assess(hardware={"status": "conservative_unknown_gpu"})
        self.assertEqual(result["status"], "smoke_test_passed")
        self.assertTrue(any("capacity as uncertain" in item for item in result["next_actions"]))

    def test_stale_smoke_test_does_not_count_as_success(self):
        self.save_smoke(digest="old-template-hash")
        result = self.assess()
        self.assertEqual(result["status"], "ready_for_smoke_test")
        self.assertEqual(result["stages"]["video_smoke_test"]["status"], "not_tested")
        self.assertTrue(result["stages"]["video_smoke_test"]["stale_or_unattributed_report_found"])

    def test_missing_model_blocks(self):
        result = self.assess(matching={"status": "missing_model"})
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(result["blockers"])

    def test_validation_review_and_unknown_gpu_require_review(self):
        result = self.assess(validation={"status": "review"},
                             hardware={"status": "conservative_unknown_gpu"})
        self.assertEqual(result["status"], "review_required")

    def test_high_memory_risk_blocks(self):
        result = self.assess(hardware={"status": "high_memory_risk"})
        self.assertEqual(result["status"], "blocked")

    def test_failed_matching_smoke_test_blocks(self):
        self.save_smoke(status="failed")
        result = self.assess()
        self.assertEqual(result["status"], "blocked")

    def test_rejects_path_escape(self):
        with self.assertRaises(ValueError):
            assess_pre_generation_readiness(self.root, "../outside.json")


if __name__ == "__main__":
    unittest.main()
