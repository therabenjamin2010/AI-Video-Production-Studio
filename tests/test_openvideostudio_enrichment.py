import unittest

from engines.openvideostudio_adapter import normalize_bundle
from production.openvideostudio_enrichment import enrich_openvideostudio_package


def fixture_bundle():
    script = {"title":"Continuity test","logline":"A woman finds a key.","theme":"Mystery",
              "scenes":[{"scene_number":1,"description":"A woman finds a key."}]}
    board = {
        "character_identity":{"name_or_role":"Mara","hair":"dark hair","wardrobe":"blue coat","visual_style":"cinematic"},
        "environment_identity":{"architecture":"old house","lighting":"warm light"},
        "scenes":[{"scene_number":1,"description":"Mara opens the old door during a storm.",
                   "narrative_purpose":"Reveal","shot_size":"medium","camera_movement":"push in",
                   "mood":"tense","transition_intent":"cut","image_prompt":"Mara opens door.",
                   "video_motion_prompt":"Mara opens door.","narration_text":"The door opened.",
                   "subtitle_text":"The door opened.","duration_seconds":6.0}]
    }
    return normalize_bundle(script,board,premise="A woman finds a key.",genre="Mystery",
        style="cinematic realism",aspect_ratio="9:16",language="en",target_duration_seconds=6,
        project_id="continuity-test")


class OpenVideoStudioEnrichmentTests(unittest.TestCase):
    def test_identity_locks_and_reference_ids_are_added_to_both_jobs(self):
        bundle=fixture_bundle()
        shot=bundle["shots"][0]
        shot["generation"]["reference_asset_ids"]=[]
        character=bundle["characters"][0]
        character["visual_identity"]["reference_asset_ids"]=["char-ref-01"]
        location=bundle["locations"][0]
        location["environment_identity"]["reference_asset_ids"]=["env-ref-01"]
        timeline=[{"shot_id":shot["shot_id"],"start_seconds":0.0}]
        jobs=[{"job_id":"image-1","shot_id":shot["shot_id"],"engine":"image"},
              {"job_id":"video-1","shot_id":shot["shot_id"],"engine":"video"}]
        cast=[{"character_id":character["character_id"],"voice_profile_id":character["voice_profile_id"],
               "voice_id":None,"status":"voice_assignment_required"}]
        result=enrich_openvideostudio_package(bundle,[shot],timeline,jobs,cast)
        enriched=result["shots"][0]["generation"]
        self.assertTrue(enriched["continuity_lock_applied"])
        self.assertEqual(enriched["reference_asset_ids"],["char-ref-01","env-ref-01"])
        self.assertTrue(all(x["continuity_lock_applied"] for x in result["generation_jobs"]))
        self.assertEqual(result["continuity_report"]["identity_constraint_count"],2)

    def test_voice_is_stable_but_never_auto_approved(self):
        bundle=fixture_bundle()
        profile=bundle["voice_profiles"][0]
        profile["voice_id"]="piper-en_US-lessac-medium"
        profile["status"]="auditioning"
        cast=[{"character_id":profile["character_id"],"voice_profile_id":profile["voice_profile_id"],
               "voice_id":"piper-en_US-lessac-medium","status":"voice_assignment_required"}]
        shot=bundle["shots"][0]
        result=enrich_openvideostudio_package(bundle,[shot],
            [{"shot_id":shot["shot_id"],"start_seconds":0.0}],
            [{"job_id":"image-1","shot_id":shot["shot_id"]}],cast)
        assignment=result["voice_assignments"][0]
        self.assertEqual(assignment["voice_id"],"piper-en_US-lessac-medium")
        self.assertEqual(assignment["status"],"voice_assignment_required")
        narration=next(x for x in result["audio_plan"]["events"] if x["kind"]=="narration")
        self.assertEqual(narration["status"],"voice_assignment_required")
        self.assertFalse(result["audio_plan"]["tts_generated"])

    def test_approved_voice_creates_reusable_narration_request_without_synthesizing(self):
        bundle=fixture_bundle()
        profile=bundle["voice_profiles"][0]
        profile["voice_id"]="piper-en_US-lessac-medium"
        profile["model_name"]="models/en_US-lessac-medium.onnx"
        profile["status"]="approved"
        shot=bundle["shots"][0]
        shot["voice_profile_id"]=profile["voice_profile_id"]
        result=enrich_openvideostudio_package(bundle,[shot],
            [{"shot_id":shot["shot_id"],"start_seconds":0.0}],
            [{"job_id":"image-1","shot_id":shot["shot_id"]}],
            [{"character_id":profile["character_id"],"voice_profile_id":profile["voice_profile_id"],
              "voice_id":profile["voice_id"],"status":"voice_assignment_required"}])
        self.assertEqual(len(result["dialogue_requests"]),1)
        request=result["dialogue_requests"][0]
        self.assertEqual(request["voice_id"],"piper-en_US-lessac-medium")
        self.assertEqual(request["status"],"queued")
        self.assertFalse(result["audio_plan"]["tts_generated"])

    def test_audio_cues_remain_unmatched_without_verified_local_assets(self):
        bundle=fixture_bundle()
        shot=bundle["shots"][0]
        result=enrich_openvideostudio_package(bundle,[shot],
            [{"shot_id":shot["shot_id"],"start_seconds":0.0}],
            [{"job_id":"image-1","shot_id":shot["shot_id"]}],[])
        self.assertTrue(any(x["kind"]=="music" for x in result["audio_plan"]["events"]))
        self.assertTrue(all(x["status"]=="unmatched" for x in result["audio_plan"]["events"]
                            if x["kind"] in {"music","sound_effect","ambience"}))
        self.assertFalse(result["audio_plan"]["music_or_sfx_generated"])


if __name__=="__main__":
    unittest.main()
