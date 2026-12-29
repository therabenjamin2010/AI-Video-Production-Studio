import unittest

from generation.video_runner import build_video_requests, run_video_generation
from generation.video import MockVideoAdapter


class VideoContinuityReferenceTests(unittest.TestCase):
    def shot(self, shot_id="shot-1", characters=None, location="room-a", generation=None):
        return {
            "shot_id": shot_id,
            "project_id": "project-1",
            "scene_id": "scene-1",
            "duration_seconds": 1.0,
            "visual_action": "A character walks through the room.",
            "camera": {},
            "continuity": {
                "character_ids": characters or ["character-a"],
                "location_id": location,
            },
            "generation": generation or {"video_prompt": "A character walks through the room."},
        }

    def test_shot_keyframe_takes_priority_over_character_master(self):
        request = build_video_requests(
            [self.shot()], shot_reference_map={"shot-1": "keyframes/shot-1.png"},
            reference_map={"character-a": "characters/character-a.png"},
        )[0]
        self.assertEqual(request.reference_image_filename, "keyframes/shot-1.png")
        self.assertEqual(request.reference_image_source, "shot_keyframe")

    def test_character_master_is_used_when_shot_keyframe_is_missing(self):
        request = build_video_requests(
            [self.shot()], reference_map={"character-a": "characters/character-a.png"},
        )[0]
        self.assertEqual(request.reference_image_filename, "characters/character-a.png")
        self.assertEqual(request.reference_image_source, "character_master")

    def test_environment_master_is_used_when_character_reference_is_missing(self):
        request = build_video_requests(
            [self.shot(characters=["unknown-character"])],
            reference_map={"room-a": "environments/room-a.png"},
        )[0]
        self.assertEqual(request.reference_image_filename, "environments/room-a.png")
        self.assertEqual(request.reference_image_source, "environment_master")

    def test_explicit_shot_reference_overrides_reference_maps(self):
        request = build_video_requests(
            [self.shot(generation={"video_prompt": "Walk.", "reference_image_filename": "approved/final.png"})],
            shot_reference_map={"shot-1": "keyframes/shot-1.png"},
            reference_map={"character-a": "characters/character-a.png"},
        )[0]
        self.assertEqual(request.reference_image_filename, "approved/final.png")
        self.assertEqual(request.reference_image_source, "explicit_shot")

    def test_per_shot_local_image_is_recorded_as_reference_source(self):
        request = build_video_requests(
            [self.shot(generation={"video_prompt": "Walk.", "reference_image_path": "assets/refs/shot.png"})]
        )[0]
        self.assertEqual(request.reference_image_source, "shot_local_image")
        self.assertEqual(request.reference_image_path, "assets/refs/shot.png")

    def test_only_approved_character_and_environment_locks_enter_prompts(self):
        shot = self.shot()
        approved_characters = [{
            "character_id": "character-a", "display_name": "Mara", "status": "approved",
            "visual_identity": {
                "face": "oval face, scar above left eyebrow",
                "hair": "short black curls",
                "wardrobe_baseline": "dark green coat",
                "locked_attributes": ["brown eyes"],
            },
        }]
        approved_environments = [{
            "location_id": "room-a", "display_name": "Old Archive", "status": "approved",
            "environment_identity": {
                "architecture": "Gothic stone arches",
                "lighting_baseline": "cool window light",
                "locked_attributes": ["iron spiral staircase"],
            },
        }]
        request = build_video_requests(
            [shot], character_bibles=approved_characters,
            environment_bibles=approved_environments,
        )[0]
        self.assertIn("Mara", request.prompt)
        self.assertIn("short black curls", request.prompt)
        self.assertIn("dark green coat", request.prompt)
        self.assertIn("Gothic stone arches", request.prompt)
        self.assertIn("iron spiral staircase", request.prompt)

    def test_unapproved_bible_details_are_not_added_to_prompts(self):
        request = build_video_requests(
            [self.shot()],
            character_bibles=[{
                "character_id": "character-a", "status": "needs_review",
                "visual_identity": {"face": "unverified face description"},
            }],
        )[0]
        self.assertNotIn("unverified face description", request.prompt)

    def test_video_request_records_selected_and_unselected_reference_asset_ids(self):
        shot = self.shot(generation={
            "video_prompt": "Walk.",
            "reference_asset_ids": ["ref-character-a", "ref-environment-room-a"],
        })
        request = build_video_requests(
            [shot],
            reference_map={
                "ref-character-a": "characters/character-a.png",
                "ref-environment-room-a": "environments/room-a.png",
            },
        )[0]
        self.assertEqual(request.reference_image_asset_id, "ref-character-a")
        self.assertEqual(request.reference_image_filename, "characters/character-a.png")
        self.assertEqual(request.reference_asset_ids,
                         ("ref-character-a", "ref-environment-room-a"))

    def test_explicit_shot_reference_does_not_claim_master_asset_was_selected(self):
        shot = self.shot(generation={
            "video_prompt": "Walk.",
            "reference_image_filename": "shots/final.png",
            "reference_asset_ids": ["ref-character-a"],
        })
        request = build_video_requests(
            [shot], reference_map={"ref-character-a": "characters/character-a.png"}
        )[0]
        self.assertEqual(request.reference_image_asset_id, None)
        self.assertEqual(request.reference_image_filename, "shots/final.png")

    def test_generation_audit_identifies_unconditioned_declared_references(self):
        shot = self.shot(generation={
            "video_prompt": "Walk.",
            "reference_asset_ids": ["ref-character-a", "ref-environment-room-a"],
        })
        manifest = run_video_generation(
            [shot], MockVideoAdapter(),
            reference_map={
                "ref-character-a": "characters/character-a.png",
                "ref-environment-room-a": "environments/room-a.png",
            },
        )
        audit = manifest["reference_audit"][0]
        self.assertEqual(audit["selected_reference_asset_id"], "ref-character-a")
        self.assertEqual(audit["unselected_reference_asset_ids"], ["ref-environment-room-a"])
        self.assertEqual(audit["reference_selection_status"], "some_declared_assets_not_conditioned")
        self.assertEqual(audit["asset_id_resolution"], "resolved_to_selected_reference")
        self.assertEqual(manifest["reference_audit_summary"]["shots_with_unselected_reference_assets"], 1)

    def test_missing_reference_is_left_visible_for_i2v_preflight(self):
        request = build_video_requests([self.shot()])[0]
        self.assertIsNone(request.reference_image_filename)
        self.assertIsNone(request.reference_image_source)


if __name__ == "__main__":
    unittest.main()
