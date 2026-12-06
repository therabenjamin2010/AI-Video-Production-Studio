import unittest
from audio.timeline import build_audio_timeline


class AudioTimelineTests(unittest.TestCase):
    def setUp(self):
        self.scenes = [
            {"scene_id": "scene-001", "estimated_duration_seconds": 10,
             "dialogue_blocks": [
                 {"character_id": "mara", "text": "Hello there."},
                 {"character_id": "noah", "text": "I heard you."}]},
            {"scene_id": "scene-002", "estimated_duration_seconds": 6,
             "dialogue_blocks": [{"character_id": "mara", "text": "Let's go."}]},
        ]
        self.shots = [
            {"scene_id": "scene-001", "shot_id": "shot-1", "order": 1,
             "duration_seconds": 5, "sound": [{"kind": "ambience", "description": "Rain"}]},
            {"scene_id": "scene-001", "shot_id": "shot-2", "order": 2,
             "duration_seconds": 5, "sound": []},
            {"scene_id": "scene-002", "shot_id": "shot-3", "order": 1,
             "duration_seconds": 6, "sound": []},
        ]
        self.manifest = {"results": [
            {"dialogue_id": "scene-001-mara-001", "audio_file": "mara.wav",
             "voice_id": "voice-a", "duration_seconds": 1.25, "status": "generated"},
        ]}

    def test_uses_measured_audio_and_estimates_missing_audio(self):
        timeline = build_audio_timeline(self.scenes, self.shots, self.manifest)
        dialogue = [e for e in timeline["events"] if e["kind"] == "dialogue"]
        self.assertEqual(dialogue[0]["duration_source"], "measured")
        self.assertEqual(dialogue[0]["duration_seconds"], 1.25)
        self.assertEqual(dialogue[1]["duration_source"], "estimated")
        self.assertEqual(dialogue[2]["start_seconds"], 10.0)

    def test_assigns_dialogue_to_shot_by_midpoint(self):
        timeline = build_audio_timeline(self.scenes, self.shots, self.manifest)
        dialogue = [e for e in timeline["events"] if e["kind"] == "dialogue"]
        self.assertEqual(dialogue[0]["shot_id"], "shot-1")

    def test_creates_planned_sound_cues(self):
        timeline = build_audio_timeline(self.scenes, self.shots, self.manifest)
        cues = [e for e in timeline["events"] if e["kind"] == "ambience"]
        self.assertEqual(len(cues), 1)
        self.assertEqual(cues[0]["status"], "planned")
        self.assertEqual(cues[0]["duration_seconds"], 5)

    def test_integrates_sound_design_assets_into_timeline(self):
        sound_plan = {"events": [{
            "event_id": "music-scene-001", "kind": "music", "scene_id": "scene-001",
            "asset_id": "score-a", "audio_file": "score.wav", "start_seconds": 0,
            "duration_seconds": 10, "end_seconds": 10, "status": "matched"
        }], "warnings": ["one unmatched cue"]}
        timeline = build_audio_timeline(self.scenes, self.shots, self.manifest,
                                        sound_design_plan=sound_plan)
        music = [e for e in timeline["events"] if e["kind"] == "music"]
        self.assertEqual(music[0]["audio_file"], "score.wav")
        self.assertFalse(any(e["kind"] == "ambience" for e in timeline["events"]))
        self.assertIn("one unmatched cue", timeline["warnings"])

    def test_reports_dialogue_overflow(self):
        scenes = [{"scene_id": "scene-001", "estimated_duration_seconds": 0.5,
                   "dialogue_blocks": [{"character_id": "mara", "text": "This sentence is much too long."}]}]
        timeline = build_audio_timeline(scenes, [], {"results": []})
        self.assertTrue(any("past scene end" in warning for warning in timeline["warnings"]))

    def test_rejects_duplicate_dialogue_audio_ids(self):
        manifest = {"results": [
            {"dialogue_id": "scene-001-mara-001"},
            {"dialogue_id": "scene-001-mara-001"},
        ]}
        with self.assertRaisesRegex(ValueError, "duplicate dialogue"):
            build_audio_timeline(self.scenes, self.shots, manifest)

    def test_rejects_non_positive_scene_duration(self):
        with self.assertRaisesRegex(ValueError, "no positive duration"):
            build_audio_timeline([{"scene_id": "scene-x", "dialogue_blocks": []}], [], {"results": []})


if __name__ == "__main__":
    unittest.main()
