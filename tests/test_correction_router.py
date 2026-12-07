import unittest
from quality.correction_router import route_correction, route_correction_plan


class CorrectionRouterTests(unittest.TestCase):
    def test_appearance_mismatch_routes_to_keyframe_regeneration_candidate(self):
        result = route_correction([{"issue": "face_appearance_mismatch"}], [{"source": "face"}])
        self.assertEqual(result["action"], "image_keyframe_regeneration_candidate")
        self.assertEqual(result["evidence_sources"], ["face"])
        self.assertTrue(result["human_approval_required"])
        self.assertFalse(result["automatic_generation_performed"])

    def test_motion_issue_routes_to_video_candidate(self):
        result = route_correction([{"issue": "low_visual_change_stretch"}])
        self.assertEqual(result["action"], "video_regeneration_candidate")
        self.assertIn("approved keyframes", result["required_inputs"])

    def test_cut_or_stream_issue_routes_to_editing_first(self):
        result = route_correction([{"issue": "abrupt_visual_change_suspected"}])
        self.assertEqual(result["action"], "editing_timeline_correction")
        technical = route_correction([{"issue": "technical_video_issue"}])
        self.assertEqual(technical["action"], "editing_timeline_correction")

    def test_audio_findings_route_to_audio(self):
        result = route_correction([{"issue": "voice_mismatch"}, {"issue": "audio_clipping"}])
        self.assertEqual(result["action"], "audio_correction")

    def test_uncertain_evidence_overrides_regeneration(self):
        result = route_correction([
            {"issue": "face_appearance_mismatch"},
            {"issue": "unassigned_detection_requires_human_mapping"}])
        self.assertEqual(result["action"], "manual_review")

    def test_missing_frames_never_routes_to_generation(self):
        result = route_correction([{"issue": "no_frames_supplied"}])
        self.assertEqual(result["action"], "manual_review")
        self.assertFalse(result["automatic_generation_performed"])

    def test_unknown_codes_fall_back_to_manual_review(self):
        self.assertEqual(route_correction([{"issue": "unmapped_future_code"}])["action"], "manual_review")

    def test_technical_image_fault_routes_to_non_generative_file_repair(self):
        for issue in ("technical_image_issue", "image_decode_failure"):
            result = route_correction([{"issue": issue}])
            self.assertEqual(result["action"], "technical_file_repair")
            self.assertIn("original media file", result["required_inputs"])
            self.assertTrue(result["human_approval_required"])
            self.assertFalse(result["automatic_generation_performed"])

    def test_plan_integration_does_not_change_approval_or_execution(self):
        plan = {"corrections": [{"corrections": [{"issue": "expected_entity_not_detected"}],
                                 "diagnostic_evidence": [], "human_edit": {"approved": False},
                                 "execution_status": "draft_only_not_executable"}]}
        result = route_correction_plan(plan)
        item = result["corrections"][0]
        self.assertEqual(item["correction_route"]["action"], "image_keyframe_regeneration_candidate")
        self.assertFalse(item["human_edit"]["approved"])
        self.assertEqual(item["execution_status"], "draft_only_not_executable")
        self.assertFalse(result["correction_routing"]["automatic_action_performed"])


if __name__ == "__main__":
    unittest.main()
