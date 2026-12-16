import json
import tempfile
import unittest
from pathlib import Path

from production.scene_to_shot_pipeline import build_scene_to_shot_plan
from production.audio_package import (prepare_audio_package, generate_audio_package, render_audio_package)


SCRIPT = """Title: Audio Package Test

INT. ROOM - NIGHT

A frightened woman opens a door.

MARA
What was that?
"""


class AudioPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        build_scene_to_shot_plan(self.root, {"project_id": "audio-film",
            "title": "Audio Film", "screenplay_text": SCRIPT,
            "visual_style": "cinematic_photoreal", "aspect_ratio": "16:9",
            "fps": 24, "shots_per_scene": 1})
        self.base = self.root / "build/scene-to-shot/audio-film"
        self.catalog_path = self.root / "audio/catalog.json"
        self.catalog_path.parent.mkdir(parents=True)
        self.music = self.root / "audio/music/mystery.wav"
        self.music.parent.mkdir(parents=True)
        self.music.write_bytes(b"music")
        self.effect = self.root / "audio/sfx/door.wav"
        self.effect.parent.mkdir(parents=True)
        self.effect.write_bytes(b"effect")
        self.catalog_path.write_text(json.dumps({"assets": [
            {"asset_id": "mystery-score", "kind": "music", "path": "audio/music/mystery.wav",
             "tags": ["mysterious", "dark", "suspense"], "moods": ["mysterious"],
             "license_status": "verified", "license_name": "CC0"},
            {"asset_id": "door-effect", "kind": "sound_effect", "path": "audio/sfx/door.wav",
             "tags": ["door", "wood", "opening"], "license_status": "verified", "license_name": "CC0"}
        ]}))

    def tearDown(self):
        self.temp.cleanup()

    def test_empty_starter_catalog_builds_timeline_without_claiming_licensed_assets(self):
        empty_catalog = self.root / "audio/audio_catalog.json"
        empty_catalog.parent.mkdir(parents=True, exist_ok=True)
        empty_catalog.write_text(json.dumps({"catalog_version": 1, "assets": []}))
        result = prepare_audio_package(self.root, "audio-film", "audio/audio_catalog.json")
        self.assertEqual(result["status"], "ready_for_audio_review")
        self.assertEqual(result["summary"]["matched_sound_assets"], 0)
        self.assertGreaterEqual(result["summary"]["unmatched_sound_cues"], 0)
        self.assertFalse(result["real_audio_generated"])

    def test_builds_timeline_and_matches_verified_audio_assets(self):
        result = prepare_audio_package(self.root, "audio-film", "audio/catalog.json")
        self.assertEqual(result["status"], "ready_for_audio_review")
        self.assertGreaterEqual(result["summary"]["matched_sound_assets"], 1)
        self.assertTrue((self.base / "audio_timeline.json").is_file())
        timeline = json.loads((self.base / "audio_timeline.json").read_text())
        self.assertTrue(any(e["kind"] == "dialogue" for e in timeline["events"]))
        self.assertFalse(result["real_audio_generated"])

    def test_preserves_character_voice_assignment_and_checks_wav_exists(self):
        wav = self.root / "audio/voices/mara.wav"
        wav.parent.mkdir(parents=True)
        wav.write_bytes(b"voice")
        manifest = self.root / "audio/dialogue.json"
        manifest.write_text(json.dumps({"results": [{
            "dialogue_id": "scene-001-mara-001", "status": "generated",
            "audio_file": "audio/voices/mara.wav", "voice_id": "piper-mara",
            "duration_seconds": 1.4
        }]}))
        result = prepare_audio_package(self.root, "audio-film", "audio/catalog.json", "audio/dialogue.json")
        self.assertEqual(result["summary"]["dialogue_audio_files_verified"], 1)
        self.assertEqual(result["summary"]["voice_assignments"]["mara"], ["piper-mara"])

    def test_rejects_missing_generated_dialogue_file(self):
        manifest = self.root / "audio/dialogue.json"
        manifest.write_text(json.dumps({"results": [{
            "dialogue_id": "scene-001-mara-001", "status": "generated",
            "audio_file": "audio/voices/missing.wav", "voice_id": "piper-mara"
        }]}))
        with self.assertRaisesRegex(ValueError, "missing or empty"):
            prepare_audio_package(self.root, "audio-film", "audio/catalog.json", "audio/dialogue.json")

    def test_rejects_unverified_or_missing_catalog_asset_path(self):
        data = json.loads(self.catalog_path.read_text())
        data["assets"][0]["path"] = "../../outside.wav"
        self.catalog_path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "escapes"):
            prepare_audio_package(self.root, "audio-film", "audio/catalog.json")

    def test_rejects_missing_production_package(self):
        with self.assertRaisesRegex(ValueError, "does not exist"):
            prepare_audio_package(self.root, "missing-film", "audio/catalog.json")

    def test_mock_generation_updates_plan_and_timeline_without_real_audio(self):
        prepared = prepare_audio_package(self.root, "audio-film", "audio/catalog.json")
        plan_path = self.root / prepared["sound_design_plan_file"]
        plan = json.loads(plan_path.read_text())
        plan["events"] = [{
            "event_id": "test-wind", "kind": "ambience", "status": "unmatched",
            "description": "soft wind outside the room", "start_seconds": 0,
            "duration_seconds": 4, "end_seconds": 4
        }]
        plan_path.write_text(json.dumps(plan))
        result = generate_audio_package(self.root, "audio-film",
            prepared["sound_design_plan_file"], backend_name="mock", music_backend_name="mock")
        self.assertEqual(result["status"], "simulated")
        self.assertFalse(result["real_audio_generated"])
        self.assertEqual(result["generation"]["simulated_count"], 1)
        generated_plan = self.root / result["sound_design_plan_file"]
        generated_timeline = self.root / result["audio_timeline_file"]
        self.assertTrue(generated_plan.is_file())
        self.assertTrue(generated_timeline.is_file())
        self.assertTrue(generated_plan.read_bytes().endswith(bytes([10])))
        self.assertTrue(generated_timeline.read_bytes().endswith(bytes([10])))
        json.loads(generated_plan.read_text(encoding="utf-8"))
        json.loads(generated_timeline.read_text(encoding="utf-8"))

    def test_renders_project_audio_timeline_to_final_mix_and_report(self):
        from unittest.mock import patch
        wav = self.root / "audio/voices/mara.wav"
        wav.parent.mkdir(parents=True, exist_ok=True)
        wav.write_bytes(b"voice-audio")
        manifest = self.root / "audio/dialogue.json"
        manifest.write_text(json.dumps({"results": [{
            "dialogue_id": "scene-001-mara-001", "status": "generated",
            "audio_file": "audio/voices/mara.wav", "voice_id": "piper-mara",
            "duration_seconds": 1.2
        }]}))
        prepared = prepare_audio_package(
            self.root, "audio-film", "audio/catalog.json", "audio/dialogue.json"
        )
        captured = {}
        def fake_render(timeline, output, **kwargs):
            captured["timeline"] = timeline
            captured["output"] = output
            captured["kwargs"] = kwargs
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"rendered-wav")
            return {"size_bytes": 12, "warnings": [],
                    "mixing": {"music_ducking": True, "target_loudness_lufs": -16}}
        with patch("audio.mixer.render_timeline", side_effect=fake_render):
            result = render_audio_package(self.root, "audio-film")
        self.assertEqual(result["status"], "rendered")
        self.assertTrue(result["real_audio_rendered"])
        self.assertTrue((self.root / result["output_file"]).is_file())
        self.assertTrue((self.root / result["report_file"]).is_file())
        dialogue = next(e for e in captured["timeline"]["events"] if e["kind"] == "dialogue")
        self.assertTrue(Path(dialogue["audio_file"]).is_absolute())
        self.assertEqual(captured["kwargs"]["strict_assets"], True)
        report = json.loads((self.root / result["report_file"]).read_text())
        self.assertEqual(report["output_file"], result["output_file"])

    def test_final_mix_rejects_missing_assets_and_output_path_escape(self):
        prepared = prepare_audio_package(self.root, "audio-film", "audio/catalog.json")
        timeline_path = self.root / prepared["audio_timeline_file"]
        timeline = json.loads(timeline_path.read_text())
        timeline["events"].append({
            "event_id": "missing-bed", "kind": "ambience",
            "audio_file": "audio/missing.wav", "start_seconds": 0,
            "duration_seconds": 1, "status": "generated"
        })
        timeline_path.write_text(json.dumps(timeline))
        with self.assertRaisesRegex(FileNotFoundError, "missing or empty"):
            render_audio_package(self.root, "audio-film")
        timeline["events"] = []
        timeline_path.write_text(json.dumps(timeline))
        with self.assertRaisesRegex(ValueError, "escapes"):
            render_audio_package(self.root, "audio-film", "../outside.wav")

    def test_generation_rejects_output_path_escape(self):
        prepared = prepare_audio_package(self.root, "audio-film", "audio/catalog.json")
        with self.assertRaisesRegex(ValueError, "escapes"):
            generate_audio_package(self.root, "audio-film",
                prepared["sound_design_plan_file"], output_dir="../outside")


    def test_dialogue_synthesis_writes_project_relative_audio_paths(self):
        from unittest.mock import patch
        from production.audio_package import synthesize_dialogue_package
        scenes = [{"scene_id": "scene-001", "estimated_duration_seconds": 5,
                   "dialogue_blocks": [{"character_id": "mara", "text": "Hello."}]}]
        scenes_path = self.base / "scenes.json"
        scenes_path.write_text(json.dumps(scenes))
        model = self.root / "models" / "mara.onnx"
        model.parent.mkdir()
        model.write_bytes(b"model")
        executable = self.root / ".venvs/piper/bin/piper"
        executable.parent.mkdir(parents=True)
        executable.write_bytes(b"piper")
        cast = self.root / "build/approved_voice_cast.json"
        cast.parent.mkdir(parents=True, exist_ok=True)
        cast.write_text(json.dumps({"assignments": [{
            "character_id": "mara", "voice_profile": {
                "status": "approved", "voice_id": "mara-en",
                "voice_profile_id": "mara-profile", "model_name": "models/mara.onnx"
            }}]}))
        generated = self.root / "build/scene-to-shot/audio-film/dialogue_audio/scene-001_mara_001.wav"
        generated.parent.mkdir(parents=True)
        generated.write_bytes(b"wav")
        fake_result = {"dialogue_count": 1, "generated_count": 1, "simulated_count": 0,
            "results": [{"dialogue_id": "scene-001-mara-001", "status": "generated",
                         "audio_file": str(generated), "voice_id": "mara-en",
                         "duration_seconds": 1.0}]}
        with patch("voice.synthesis.run_synthesis", return_value=fake_result):
            result = synthesize_dialogue_package(self.root, "audio-film",
                str(scenes_path.relative_to(self.root)), "build/approved_voice_cast.json",
                str(executable.relative_to(self.root)), reviewer="Director", confirmed=True)
        manifest = json.loads((self.root / result["manifest_file"]).read_text())
        self.assertEqual(manifest["results"][0]["audio_file"],
                         "build/scene-to-shot/audio-film/dialogue_audio/scene-001_mara_001.wav")
        self.assertTrue((self.root / result["audio_timeline_file"]).is_file())

    def test_dialogue_package_requires_explicit_confirmation(self):
        import tempfile
        from production.audio_package import synthesize_dialogue_package
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "Explicit confirmation"):
                synthesize_dialogue_package(folder, "film-1", "scenes.json", "cast.json")


    def test_procedural_generation_integrates_real_wav_into_project_timeline(self):
        prepared = prepare_audio_package(self.root, "audio-film", "audio/catalog.json")
        plan_path = self.root / prepared["sound_design_plan_file"]
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan["events"] = [{
            "event_id": "wind-bed", "kind": "ambience", "status": "unmatched",
            "description": "soft wind outside the room", "start_seconds": 0,
            "duration_seconds": 1.25, "end_seconds": 1.25
        }, {
            "event_id": "score-bed", "kind": "music", "status": "unmatched",
            "description": "quiet cinematic suspense score", "start_seconds": 0,
            "duration_seconds": 1.5, "end_seconds": 1.5
        }]
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        result = generate_audio_package(
            self.root, "audio-film", prepared["sound_design_plan_file"],
            backend_name="procedural", music_backend_name="procedural", seed=21
        )
        self.assertEqual(result["status"], "generated")
        self.assertTrue(result["real_audio_generated"])
        self.assertEqual(result["generation"]["generated_count"], 2)
        self.assertEqual(result["generation"]["backend"], "procedural")
        self.assertEqual(result["generation"]["music_backend"], "procedural")
        generated_plan = json.loads((self.root / result["sound_design_plan_file"]).read_text())
        generated_events = generated_plan["events"]
        self.assertTrue(all(e["status"] == "generated" for e in generated_events))
        self.assertTrue(all(Path(e["audio_file"]).is_file() for e in generated_events))
        timeline = json.loads((self.root / result["audio_timeline_file"]).read_text())
        self.assertTrue(any(e.get("kind") == "ambience" for e in timeline["events"]))
        self.assertTrue(any(e.get("kind") == "music" for e in timeline["events"]))


if __name__ == "__main__":
    unittest.main()
