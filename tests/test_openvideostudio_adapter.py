import unittest

from engines.openvideostudio_adapter import normalize_bundle
from schema_validation import validate_record


def sample_outputs():
    script = {
        "title": "The Last Witness",
        "logline": "A housekeeper discovers the truth behind a locked-room murder.",
        "theme": "Truth and betrayal",
        "scene_count": 2,
        "scenes": [
            {"scene_number": 1, "description": "A housekeeper finds the wealthy owner motionless in the locked study."},
            {"scene_number": 2, "description": "A detective notices an old family portrait hiding a second key."},
        ],
    }
    storyboard = {
        "character_identity": {
            "name_or_role": "the housekeeper",
            "approx_age": "early 30s",
            "gender_presentation": "female",
            "hair": "dark brown hair tied back",
            "face_shape": "oval face",
            "skin_tone": "medium brown skin",
            "eye_features": "alert dark eyes",
            "distinctive_features": "small scar over left eyebrow",
            "wardrobe": "charcoal housekeeper uniform",
            "accessories": "small silver key ring",
            "body_build": "slim build",
            "visual_style": "cinematic realism",
        },
        "environment_identity": {
            "architecture": "old English-style mansion",
            "materials": "dark oak, stone, brass",
            "lighting": "low warm practical lighting",
            "weather": "rain outside",
            "time_of_day": "night",
            "color_palette": "deep brown, amber, slate blue",
            "landmarks": "large antique portrait above the fireplace",
            "props": "brass keys and a grandfather clock",
            "camera_language": "slow controlled push-ins",
        },
        "scenes": [
            {
                "scene_number": 1,
                "description": "A housekeeper finds the wealthy owner motionless in the locked study.",
                "narrative_purpose": "Establish the murder and the suspect.",
                "visual_change": "",
                "camera_change": "",
                "shot_size": "medium",
                "camera_movement": "slow push-in",
                "mood": "tense, eerie",
                "transition_intent": "hard cut",
                "image_prompt": "Cinematic medium shot of a housekeeper discovering a body in a dark study.",
                "negative_prompt": "blurry, distorted hands, extra limbs",
                "video_motion_prompt": "Camera slowly pushes toward the housekeeper as she freezes.",
                "narration_text": "The housekeeper found the body before anyone else.",
                "subtitle_text": "She found the body first.",
                "duration_seconds": 5.0,
                "continuity_from_previous": "",
            },
            {
                "scene_number": 2,
                "description": "A detective notices an old family portrait hiding a second key.",
                "narrative_purpose": "Reveal the first clue.",
                "visual_change": "The portrait shifts and reveals a hidden key.",
                "camera_change": "Cuts from medium to close-up.",
                "shot_size": "close-up",
                "camera_movement": "slow pan right",
                "mood": "suspenseful",
                "transition_intent": "match cut",
                "image_prompt": "Close-up of an antique portrait concealing a brass key.",
                "negative_prompt": "blurry, unreadable text, warped frame",
                "video_motion_prompt": "The camera pans right as the portrait moves and a key appears.",
                "narration_text": "But the mansion held a secret no one had noticed.",
                "subtitle_text": "The mansion held a secret.",
                "duration_seconds": 5.0,
                "continuity_from_previous": "The detective moves from the study toward the fireplace.",
            },
        ],
        "narrative_quality_warnings": [],
    }
    return script, storyboard


class OpenVideoStudioAdapterTests(unittest.TestCase):
    def test_normalized_bundle_validates_against_studio_schemas(self):
        script, storyboard = sample_outputs()
        bundle = normalize_bundle(
            script,
            storyboard,
            premise="A housekeeper is suspected after a locked-room murder.",
            genre="Mystery drama",
            style="cinematic realism",
            aspect_ratio="16:9",
            language="en",
            target_duration_seconds=10,
            project_id="last-witness-test",
        )
        self.assertEqual(bundle["report"]["result"], "PASS")
        self.assertEqual(bundle["report"]["schema_result"], "PASS")
        self.assertEqual(bundle["report"]["duration_acceptance"], "PASS")
        self.assertEqual(len(bundle["scenes"]), 2)
        self.assertEqual(len(bundle["shots"]), 2)
        for record in [bundle["project"]]:
            self.assertEqual(validate_record(record, "project"), [])
        self.assertEqual(validate_record(bundle["script"], "script"), [])
        for record in bundle["scenes"]:
            self.assertEqual(validate_record(record, "scene"), [])
        for record in bundle["shots"]:
            self.assertEqual(validate_record(record, "shot"), [])
        for record in bundle["characters"]:
            self.assertEqual(validate_record(record, "character"), [])
        for record in bundle["locations"]:
            self.assertEqual(validate_record(record, "location"), [])
        for record in bundle["voice_profiles"]:
            self.assertEqual(validate_record(record, "voice-profile"), [])

    def test_voiceover_and_aspect_ratio_are_preserved(self):
        script, storyboard = sample_outputs()
        bundle = normalize_bundle(
            script,
            storyboard,
            premise="A locked-room mystery.",
            genre="Mystery",
            style="cinematic realism",
            aspect_ratio="9:16",
            language="en",
            target_duration_seconds=10,
        )
        first = bundle["shots"][0]
        self.assertIn("found the body", first["voiceover_text"])
        self.assertEqual(first["voiceover_language"], "en")
        self.assertIn("9:16", first["generation"]["image_prompt"])
        self.assertEqual(first["camera"]["movement"], "dolly_in")

    def test_overlong_storyboard_is_schema_pass_but_production_review_required(self):
        script, storyboard = sample_outputs()
        bundle = normalize_bundle(
            script,
            storyboard,
            premise="A mystery.",
            genre="Mystery",
            style="cinematic",
            aspect_ratio="16:9",
            language="en",
            target_duration_seconds=5,
        )
        report = bundle["report"]
        self.assertEqual(report["result"], "PASS_WITH_WARNINGS")
        self.assertEqual(report["schema_result"], "PASS")
        self.assertEqual(report["duration_acceptance"], "FAIL")
        self.assertEqual(report["production_readiness"], "REVIEW_REQUIRED")
        self.assertFalse(report["duration_within_20_percent"])

    def test_mismatched_scene_numbers_are_rejected(self):
        script, storyboard = sample_outputs()
        storyboard["scenes"][1]["scene_number"] = 3
        with self.assertRaisesRegex(ValueError, "scene numbers do not match"):
            normalize_bundle(
                script,
                storyboard,
                premise="A mystery.",
                genre="Mystery",
                style="cinematic",
                aspect_ratio="16:9",
                language="en",
                target_duration_seconds=10,
            )


if __name__ == "__main__":
    unittest.main()
