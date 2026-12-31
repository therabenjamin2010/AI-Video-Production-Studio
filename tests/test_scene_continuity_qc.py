import unittest

from production.scene_continuity import build_scene_continuity
from quality.scene_continuity_qc import build_scene_continuity_qc


class SceneContinuityQCTests(unittest.TestCase):
    def setUp(self):
        self.storyboard = {
            "project_id": "demo",
            "shots": [
                {"project_id": "demo", "scene_id": "scene-1", "shot_id": "shot-a",
                 "duration_seconds": 6, "continuity": {"character_ids": ["hero"], "location_id": "penthouse"},
                 "visual_style": "cinematic", "lighting": {"time_of_day": "night"}},
                {"project_id": "demo", "scene_id": "scene-1", "shot_id": "shot-b",
                 "duration_seconds": 8, "continuity": {"character_ids": ["hero"], "location_id": "penthouse"},
                 "visual_style": "cinematic", "lighting": {"time_of_day": "night"}},
            ],
        }
        self.continuity = build_scene_continuity(self.storyboard, width=1280, height=720, fps=24)
        self.video = {
            "requests": [
                {"job_id": "job-a", "shot_id": "shot-a", "scene_id": "scene-1",
                 "duration_seconds": 6, "width": 1280, "height": 720, "fps": 24, "engine": "blender"},
                {"job_id": "job-b", "shot_id": "shot-b", "scene_id": "scene-1",
                 "duration_seconds": 8, "width": 1280, "height": 720, "fps": 24, "engine": "wan"},
            ],
            "results": [
                {"job_id": "job-a", "status": "succeeded", "output_uri": "a.mp4"},
                {"job_id": "job-b", "status": "succeeded", "output_uri": "b.mp4"},
            ],
        }
        self.technical = {"assets": [
            {"asset_id": "job-a", "status": "inspected", "width": 1280, "height": 720},
            {"asset_id": "job-b", "status": "inspected", "width": 1280, "height": 720},
        ]}

    def run_qc(self, **kwargs):
        return build_scene_continuity_qc(
            self.storyboard, self.continuity, self.video, self.technical,
            width=1280, height=720, fps=24, **kwargs
        )

    def test_mixed_engine_shots_share_scene_lock_and_ordered_boundary(self):
        report = self.run_qc()
        self.assertEqual(report["decision"], "review")
        self.assertEqual(report["summary"]["pass_count"], 2)
        self.assertEqual(report["summary"]["boundary_count"], 1)
        self.assertEqual(report["scene_boundaries"][0]["status"], "pass")
        self.assertEqual(report["shots"][0]["engine"], "blender")
        self.assertEqual(report["shots"][1]["engine"], "wan")
        self.assertIn("face_appearance", report["unconfigured_visual_checks"])

    def test_face_and_region_reports_are_joined_by_job_id(self):
        report = self.run_qc(
            face_report={"results": [
                {"asset_id": "job-a", "status": "pass"},
                {"asset_id": "job-b", "status": "review", "reason": "face_similarity_below_threshold"},
            ]},
            region_report={"results": [
                {"asset_id": "job-a", "status": "pass"},
                {"asset_id": "job-b", "status": "pass"},
            ]},
        )
        self.assertEqual(report["shots"][0]["checks"]["face_appearance"]["status"], "pass")
        self.assertEqual(report["shots"][1]["checks"]["face_appearance"]["status"], "review")
        self.assertEqual(report["shots"][1]["checks"]["wardrobe_environment_regions"]["status"], "pass")

    def test_duration_mismatch_blocks_shot(self):
        self.video["requests"][1]["duration_seconds"] = 9
        report = self.run_qc()
        self.assertEqual(report["shots"][1]["status"], "blocked")
        self.assertIn("shot_duration_mismatch", {x["code"] for x in report["shots"][1]["issues"]})
        self.assertEqual(report["decision"], "blocked")

    def test_missing_shot_request_blocks_assembly_readiness(self):
        self.video["requests"].pop()
        self.video["results"].pop()
        self.technical["assets"].pop()
        report = self.run_qc()
        self.assertEqual(report["coverage"]["missing_shots"], ["shot-b"])
        self.assertEqual(report["decision"], "blocked")

    def test_stale_continuity_manifest_is_rejected(self):
        stale = dict(self.continuity)
        stale["shots"] = dict(stale["shots"])
        stale["shots"]["shot-b"] = dict(stale["shots"]["shot-b"], visual_style="different")
        with self.assertRaisesRegex(ValueError, "stale or differs"):
            build_scene_continuity_qc(
                self.storyboard, stale, self.video, self.technical,
                width=1280, height=720, fps=24
            )

    def test_character_tracking_identity_switch_is_reported_for_human_review(self):
        report = self.run_qc(tracking_report={"results": [
            {"asset_id": "job-a", "status": "pass"},
            {"asset_id": "job-b", "status": "review",
             "issues": [{"code": "possible_identity_label_switch"}]},
        ]})
        self.assertEqual(report["shots"][1]["checks"]["character_tracking"]["status"], "review")
        self.assertEqual(report["shots"][1]["status"], "review")

    def test_simulated_mock_output_requires_review_but_does_not_block_offline_workflow(self):
        self.video["results"] = [
            {"job_id": "job-a", "status": "simulated"},
            {"job_id": "job-b", "status": "simulated"},
        ]
        self.technical["assets"] = [
            {"asset_id": "job-a", "status": "not_inspected"},
            {"asset_id": "job-b", "status": "not_inspected"},
        ]
        report = self.run_qc()
        self.assertEqual(report["decision"], "review")
        self.assertEqual(report["summary"]["blocked_count"], 0)
        self.assertIn("simulated_output_not_visually_inspected",
                      {issue["code"] for shot in report["shots"] for issue in shot["issues"]})

    def test_failed_technical_qc_blocks_shot(self):
        self.technical["assets"][0]["status"] = "failed"
        report = self.run_qc()
        self.assertEqual(report["shots"][0]["status"], "blocked")
        self.assertEqual(report["decision"], "blocked")


if __name__ == "__main__":
    unittest.main()
