import unittest
from quality.review import build_review_package

class ReviewPackageTests(unittest.TestCase):
    def setUp(self):
        self.manifest={"project_id":"p","requests":[{"asset_id":"a","shot_id":"shot-1","prompt":"original prompt","width":1024}],
                       "results":[{"asset_id":"a","status":"success","output_uri":"a.png"}]}
        self.qc={"assets":[{"asset_id":"a","status":"inspected","issues":[]}]}

    def test_technical_pass_without_semantic_check_is_not_claimed_as_full_pass(self):
        report=build_review_package(self.manifest,self.qc)
        self.assertEqual(report["assets"][0]["status"],"technical_pass")
        self.assertFalse(report["semantic_check_enabled"])

    def test_semantic_pass_allows_pass(self):
        sem={"results":[{"asset_id":"a","status":"pass","best_similarity":0.9}]}
        self.assertEqual(build_review_package(self.manifest,self.qc,sem)["assets"][0]["status"],"pass")

    def test_semantic_review_queues_original_request_for_approval(self):
        sem={"results":[{"asset_id":"a","status":"review"}]}
        report=build_review_package(self.manifest,self.qc,sem)
        entry=report["regeneration_queue"][0]
        self.assertEqual(entry["status"],"queued_for_human_approval")
        self.assertEqual(entry["regeneration_request"]["prompt"],"original prompt")
        self.assertFalse(report["automatic_regeneration_performed"])

    def test_face_appearance_review_blocks_full_visual_pass(self):
        face={"results":[{"asset_id":"a","status":"review","reason":"multiple_faces_detected"}]}
        report=build_review_package(self.manifest,self.qc,face_report=face)
        self.assertEqual(report["assets"][0]["status"],"review")
        self.assertEqual(report["assets"][0]["face_appearance_status"],"review")
        self.assertIn("multiple_faces_detected",report["assets"][0]["reasons"])
        self.assertTrue(report["face_appearance_check_enabled"])

    def test_face_appearance_pass_can_clear_optional_gate(self):
        face={"results":[{"asset_id":"a","status":"pass"}]}
        report=build_review_package(self.manifest,self.qc,face_report=face)
        self.assertEqual(report["assets"][0]["status"],"technical_pass")
        self.assertEqual(report["assets"][0]["face_appearance_status"],"pass")

    def test_sequence_continuity_failure_queues_original_shot_request(self):
        sequence={"shots":[{"shot_id":"shot-1","status":"review",
            "reason_codes":["expected_entity_not_detected"]}]}
        report=build_review_package(self.manifest,self.qc,sequence_report=sequence)
        self.assertEqual(report["assets"][0]["status"],"review")
        self.assertEqual(report["assets"][0]["sequence_continuity_status"],"review")
        self.assertIn("expected_entity_not_detected",report["assets"][0]["reasons"])
        self.assertEqual(report["regeneration_queue"][0]["regeneration_request"]["prompt"],"original prompt")
        self.assertTrue(report["sequence_continuity_check_enabled"])
        self.assertFalse(report["automatic_regeneration_performed"])

    def test_retry_limit_is_enforced(self):
        sem={"results":[{"asset_id":"a","status":"review"}]}
        report=build_review_package(self.manifest,self.qc,sem,{"a":2},2)
        self.assertEqual(report["regeneration_queue"][0]["status"],"retry_limit_reached")

    def test_missing_request_cannot_be_regenerated(self):
        manifest={"results":[{"asset_id":"a","status":"success"}],"requests":[]}
        report=build_review_package(manifest,{"assets":[{"asset_id":"a","status":"review"}]})
        self.assertEqual(report["regeneration_queue"][0]["status"],"cannot_regenerate_missing_original_request")

    def test_generation_failure_is_blocked_not_auto_retried(self):
        manifest={"results":[{"asset_id":"a","status":"failed"}],"requests":[{"asset_id":"a"}]}
        report=build_review_package(manifest,{"assets":[{"asset_id":"a","status":"not_inspected"}]})
        self.assertEqual(report["assets"][0]["status"],"blocked")
        self.assertEqual(report["regeneration_queue"][0]["status"],"generation_failure_requires_operator_review")

    def test_negative_retry_limit_rejected(self):
        with self.assertRaises(ValueError):
            build_review_package(self.manifest,self.qc,max_attempts=-1)

if __name__=="__main__":
    unittest.main()
