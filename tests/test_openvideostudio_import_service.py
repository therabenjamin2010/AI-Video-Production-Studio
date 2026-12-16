import json
import tempfile
import unittest
from pathlib import Path

from engines.openvideostudio_adapter import normalize_bundle
from production.openvideostudio_import_service import import_openvideostudio_bundle


def make_bundle():
    script = {"title": "Pilot Story", "logline": "A woman discovers a hidden key.",
              "theme": "Discovery", "scenes": [
                  {"scene_number": 1, "description": "A woman finds a hidden key."}]}
    board = {
        "character_identity": {"name_or_role": "Mara", "hair": "dark hair",
                               "wardrobe": "blue coat", "visual_style": "cinematic"},
        "environment_identity": {"architecture": "old house", "lighting": "warm light"},
        "scenes": [{
            "scene_number": 1, "description": "A woman finds a hidden key.",
            "narrative_purpose": "Reveal the clue", "shot_size": "medium",
            "camera_movement": "slow push-in", "mood": "mysterious",
            "transition_intent": "hard cut", "image_prompt": "Mara finds a key.",
            "video_motion_prompt": "Camera pushes toward Mara.",
            "narration_text": "The key changed everything.", "subtitle_text": "Everything changed.",
            "duration_seconds": 6.0,
        }],
    }
    return normalize_bundle(script, board, premise="A woman finds a key.", genre="Mystery",
        style="cinematic realism", aspect_ratio="9:16", language="en",
        target_duration_seconds=6, project_id="pilot-story")


class OpenVideoStudioImportTests(unittest.TestCase):
    def test_import_creates_review_only_pipeline_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = import_openvideostudio_bundle(Path(tmp), {
                "project_id": "pilot-story", "bundle": make_bundle()})
            path = Path(tmp) / "build/scene-to-shot/pilot-story/production_package.json"
            package = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(result["status"], "imported_review_required")
            self.assertEqual(len(package["generation_jobs"]), 2)
            self.assertEqual(package["shots"][0]["voiceover_text"], "The key changed everything.")
            self.assertFalse(package["automatic_generation_performed"])
            self.assertTrue(any(x["kind"] == "narration" and x["text"] == "The key changed everything." for x in package["audio_plan"]["events"]))
            self.assertTrue(all(x["status"] == "planned_not_submitted" for x in package["generation_jobs"]))

    def test_import_preserves_duration_failure_as_production_review_warning(self):
        script = {"title": "Pilot Story", "logline": "A woman discovers a hidden key.",
                  "theme": "Discovery", "scenes": [
                      {"scene_number": 1, "description": "A woman finds a hidden key."}]}
        board = {
            "character_identity": {"name_or_role": "Mara", "hair": "dark hair",
                                   "wardrobe": "blue coat", "visual_style": "cinematic"},
            "environment_identity": {"architecture": "old house", "lighting": "warm light"},
            "scenes": [{
                "scene_number": 1, "description": "A woman finds a hidden key.",
                "image_prompt": "Mara finds a key.", "video_motion_prompt": "Camera pushes toward Mara.",
                "narration_text": "The key changed everything.", "duration_seconds": 12.0,
            }],
        }
        bundle = normalize_bundle(script, board, premise="A woman finds a key.", genre="Mystery",
            style="cinematic realism", aspect_ratio="9:16", language="en",
            target_duration_seconds=6, project_id="duration-review")
        self.assertEqual(bundle["report"]["duration_acceptance"], "FAIL")
        with tempfile.TemporaryDirectory() as tmp:
            result = import_openvideostudio_bundle(Path(tmp), {
                "project_id": "duration-review", "bundle": bundle})
            package = json.loads((Path(tmp) / "build/scene-to-shot/duration-review/production_package.json").read_text(encoding="utf-8"))
            self.assertEqual(result["status"], "imported_review_required")
            self.assertEqual(package["source_acceptance_report"]["duration_acceptance"], "FAIL")
            self.assertEqual(package["source_acceptance_report"]["production_readiness"], "REVIEW_REQUIRED")
            self.assertEqual(package["import_report"]["source_duration_acceptance"], "FAIL")
            self.assertFalse(package["automatic_generation_performed"])

    def test_rejects_project_id_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "does not match"):
                import_openvideostudio_bundle(Path(tmp), {
                    "project_id": "wrong-id", "bundle": make_bundle()})

    def test_refuses_overwrite_without_explicit_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = {"project_id": "pilot-story", "bundle": make_bundle()}
            import_openvideostudio_bundle(Path(tmp), payload)
            with self.assertRaises(FileExistsError):
                import_openvideostudio_bundle(Path(tmp), payload)


if __name__ == "__main__":
    unittest.main()
