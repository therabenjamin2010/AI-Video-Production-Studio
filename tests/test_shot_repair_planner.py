import unittest

from quality.shot_repair_planner import build_shot_repair_plan


class ShotRepairPlannerTests(unittest.TestCase):
    def setUp(self):
        self.qc = {"project_id": "demo", "decision": "blocked", "shots": [
            {"asset_id": "job-a", "shot_id": "shot-a", "scene_id": "scene-1", "engine": "blender",
             "issues": [{"code": "technical_qc_failed", "severity": "error"}]},
            {"asset_id": "job-b", "shot_id": "shot-b", "scene_id": "scene-1", "engine": "wan",
             "issues": []},
        ]}
        self.video = {"requests": [
            {"job_id": "job-a", "shot_id": "shot-a", "engine": "blender"},
            {"job_id": "job-b", "shot_id": "shot-b", "engine": "wan"}],
            "results": [{"job_id": "job-a", "output_uri": "old/a.mp4"},
                        {"job_id": "job-b", "output_uri": "old/b.mp4"}]}

    def test_only_failed_shot_is_planned_and_neighbor_is_untouched(self):
        plan = build_shot_repair_plan(self.qc, self.video)
        self.assertEqual(plan["summary"]["repairable_shot_count"], 1)
        self.assertEqual(plan["untouched_shot_ids"], ["shot-b"])
        shot = plan["shots"][0]
        self.assertEqual(shot["engine"], "blender")
        self.assertEqual(shot["original_output_uri"], "old/a.mp4")
        self.assertTrue(shot["preserve_original"])
        self.assertFalse(shot["regenerate_neighbors"])
        self.assertFalse(shot["execution_authorized"])

    def test_non_repairable_findings_require_manual_intervention(self):
        self.qc["shots"][0]["issues"] = [{"code": "scene_id_mismatch"}]
        plan = build_shot_repair_plan(self.qc, self.video)
        self.assertEqual(plan["shots"][0]["status"], "not_repairable")
        self.assertEqual(plan["decision"], "manual_intervention")

    def test_retry_cap_prevents_another_attempt(self):
        plan = build_shot_repair_plan(self.qc, self.video, {"attempts": {"shot-a": 2}})
        self.assertEqual(plan["shots"][0]["status"], "not_repairable")
        self.assertIn("repair_attempt_limit_reached",
                        {x["issue_code"] for x in plan["shots"][0]["blocked_reasons"]})

    def test_plan_is_never_authorized_to_execute(self):
        plan = build_shot_repair_plan(self.qc, self.video)
        self.assertFalse(plan["execution_authorized"])
        self.assertTrue(plan["human_approval_required"])

    def test_mixed_engine_repair_preserves_original_engine(self):
        plan = build_shot_repair_plan(self.qc, self.video)
        self.assertEqual(plan["shots"][0]["engine"], "blender")
        self.qc["shots"][0]["engine"] = "wan"
        plan = build_shot_repair_plan(self.qc, self.video)
        self.assertEqual(plan["shots"][0]["engine"], "wan")

    def test_invalid_retry_limit_rejected(self):
        with self.assertRaises(ValueError):
            build_shot_repair_plan(self.qc, self.video, max_attempts=0)


if __name__ == "__main__":
    unittest.main()
