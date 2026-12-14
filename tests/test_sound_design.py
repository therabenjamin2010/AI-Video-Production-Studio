import unittest
import tempfile
from pathlib import Path
from audio.sound_design import build_sound_design_plan, infer_scene_mood


class SoundDesignTests(unittest.TestCase):
    def setUp(self):
        self.scenes = [{
            "project_id": "demo", "scene_id": "scene-001",
            "slugline": "INT. ABANDONED HOUSE - NIGHT",
            "summary": "A frightened woman discovers a strange secret in the dark house.",
            "estimated_duration_seconds": 8,
        }]
        self.shots = [{
            "scene_id": "scene-001", "shot_id": "scene-001-shot-01",
            "order": 1, "duration_seconds": 8,
            "visual_action": "The woman slowly opens the old wooden door.",
            "sound": [],
        }]
        self.catalog = {"assets": [
            {"asset_id": "music-suspense", "kind": "music", "path": "audio/music/suspense.wav",
             "tags": ["cinematic", "dark", "suspense"], "moods": ["tense", "mysterious"],
             "license_status": "verified", "license_name": "CC0"},
            {"asset_id": "door-creak", "kind": "sound_effect", "path": "audio/sfx/door-creak.wav",
             "tags": ["door", "wood", "creak", "opening"], "license_status": "verified",
             "license_name": "CC0"},
            {"asset_id": "unlicensed-door", "kind": "sound_effect", "path": "bad.wav",
             "tags": ["door", "wood"], "license_status": "unknown"},
        ]}

    def test_infers_mood_from_scene_context(self):
        self.assertEqual(infer_scene_mood(self.scenes[0]), "mysterious")

    def test_selects_scene_music_and_inferred_door_effect(self):
        plan = build_sound_design_plan(self.scenes, self.shots, self.catalog)
        music = [e for e in plan["events"] if e["kind"] == "music"]
        effects = [e for e in plan["events"] if e["kind"] == "sound_effect"]
        self.assertEqual(music[0]["asset_id"], "music-suspense")
        self.assertEqual(effects[0]["asset_id"], "door-creak")
        self.assertEqual(plan["matched_count"], 2)

    def test_ignores_unverified_license_assets(self):
        catalog = {"assets": [self.catalog["assets"][2]]}
        plan = build_sound_design_plan(self.scenes, self.shots, catalog)
        self.assertEqual(plan["unmatched_count"], 2)

    def test_reports_unmatched_cues(self):
        shots = [{**self.shots[0], "visual_action": "A person stands still."}]
        plan = build_sound_design_plan(self.scenes, shots, {"assets": []})
        self.assertEqual(plan["unmatched_count"], 1)
        self.assertTrue(plan["warnings"])

    def test_respects_existing_cue_without_duplicate_inference(self):
        shots = [{**self.shots[0], "sound": [
            {"kind": "sound_effect", "description": "wooden door creaking"}
        ]}]
        plan = build_sound_design_plan(self.scenes, shots, self.catalog)
        effects = [e for e in plan["events"] if e["kind"] == "sound_effect"]
        self.assertEqual(len(effects), 1)

    def test_rejects_duplicate_catalog_ids(self):
        duplicate = {"assets": [self.catalog["assets"][0], self.catalog["assets"][0]]}
        with self.assertRaisesRegex(ValueError, "duplicate catalog"):
            build_sound_design_plan(self.scenes, self.shots, duplicate)

    def test_asset_root_requires_verified_files_to_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "music").mkdir()
            (root / "music" / "suspense.wav").write_bytes(b"not-audio-but-present")
            catalog = {"assets": [{
                "asset_id": "music-suspense", "kind": "music",
                "path": "music/suspense.wav", "tags": ["dark", "suspense"],
                "moods": ["mysterious"], "license_status": "verified",
            }]}
            original_path = catalog["assets"][0]["path"]
            plan = build_sound_design_plan(self.scenes, self.shots, catalog, asset_root=root)
            self.assertEqual(plan["matched_count"], 1)
            self.assertEqual(catalog["assets"][0]["path"], original_path)

    def test_asset_root_rejects_missing_and_traversal_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = {"assets": [{
                "asset_id": "missing", "kind": "music", "path": "missing.wav",
                "license_status": "verified",
            }]}
            with self.assertRaisesRegex(ValueError, "does not exist"):
                build_sound_design_plan(self.scenes, self.shots, missing, asset_root=root)
            traversal = {"assets": [{
                "asset_id": "escape", "kind": "music", "path": "../outside.wav",
                "license_status": "verified",
            }]}
            with self.assertRaisesRegex(ValueError, "escapes asset_root"):
                build_sound_design_plan(self.scenes, self.shots, traversal, asset_root=root)

    def test_scene_duration_cannot_be_shorter_than_shot_timeline(self):
        scenes = [{**self.scenes[0], "estimated_duration_seconds": 5}]
        with self.assertRaisesRegex(ValueError, "shorter than its shot timeline"):
            build_sound_design_plan(scenes, self.shots, self.catalog)

    def test_rejects_duplicate_scene_and_shot_ids(self):
        duplicate_scene = [self.scenes[0], {**self.scenes[0]}]
        with self.assertRaisesRegex(ValueError, "duplicate scene_id"):
            build_sound_design_plan(duplicate_scene, self.shots, self.catalog)
        duplicate_shot = [self.shots[0], {**self.shots[0], "order": 2}]
        with self.assertRaisesRegex(ValueError, "duplicate shot_id"):
            build_sound_design_plan(self.scenes, duplicate_shot, self.catalog)

    def test_rejects_orphan_shots_and_missing_shot_ids(self):
        orphan = [{**self.shots[0], "scene_id": "not-in-scenes"}]
        with self.assertRaisesRegex(ValueError, "unknown scene_id"):
            build_sound_design_plan(self.scenes, orphan, self.catalog)
        missing_id = [{key: value for key, value in self.shots[0].items() if key != "shot_id"}]
        with self.assertRaisesRegex(ValueError, "non-empty shot_id"):
            build_sound_design_plan(self.scenes, missing_id, self.catalog)

    def test_rejects_invalid_score_threshold(self):
        with self.assertRaisesRegex(ValueError, "minimum_match_score"):
            build_sound_design_plan(self.scenes, self.shots, self.catalog, 2)


if __name__ == "__main__":
    unittest.main()
