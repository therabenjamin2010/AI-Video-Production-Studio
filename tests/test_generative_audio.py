import json
import tempfile
import unittest
from unittest.mock import patch
from audio.generative import AceStepMusicGenerator
from pathlib import Path
from audio.generative import MockAudioGenerator, generate_unmatched_events


class FakeGenerator:
    def generate(self, prompt, duration_seconds, output_path, seed=None):
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"fake-wav")
        return {"status": "generated", "output_file": str(output_path),
                "duration_seconds": duration_seconds, "model_id": "fake-model",
                "sample_rate": 48000}


class GenerativeAudioTests(unittest.TestCase):
    def setUp(self):
        self.plan = {"events": [
            {"event_id": "door-01", "kind": "sound_effect", "description": "wooden door creak",
             "duration_seconds": 4, "status": "unmatched"},
            {"event_id": "rain-01", "kind": "ambience", "description": "rain falling",
             "duration_seconds": 35, "status": "unmatched"},
            {"event_id": "music-01", "kind": "music", "description": "tense score",
             "duration_seconds": 60, "status": "unmatched"},
            {"event_id": "existing-01", "kind": "sound_effect", "audio_file": "existing.wav",
             "status": "matched"},
        ]}

    def test_generates_missing_sfx_and_ambience_and_caps_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = generate_unmatched_events(self.plan, Path(tmp), FakeGenerator(), seed=7)
            self.assertEqual(result["events"][0]["status"], "generated")
            self.assertEqual(result["events"][1]["status"], "generated")
            self.assertEqual(result["events"][1]["sample_rate"], 48000)
            self.assertEqual(result["events"][2]["status"], "unmatched")
            self.assertEqual(result["events"][3]["audio_file"], "existing.wav")
            self.assertEqual(result["generation"]["generated_count"], 2)

    def test_music_backend_generates_unmatched_background_score(self):
        class MusicGenerator:
            def generate(self, prompt, duration_seconds, output_path, seed=None):
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_bytes(b"fake-music")
                return {"status": "generated", "output_file": str(output_path),
                        "duration_seconds": duration_seconds, "model_id": "ace-step-test",
                        "sample_rate": 48000}
        with tempfile.TemporaryDirectory() as tmp:
            result = generate_unmatched_events(self.plan, Path(tmp), FakeGenerator(),
                                                music_backend=MusicGenerator())
            self.assertEqual(result["events"][2]["status"], "generated")
            self.assertEqual(result["events"][2]["generation_backend"], "ace-step-test")
            self.assertEqual(result["generation"]["generated_count"], 3)

    def test_mock_is_explicitly_simulated_and_writes_no_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = generate_unmatched_events(self.plan, Path(tmp), MockAudioGenerator())
            self.assertEqual(result["events"][0]["status"], "simulated")
            self.assertIsNone(result["events"][0].get("audio_file"))
            self.assertEqual(list(Path(tmp).glob("*.wav")), [])

    def test_records_backend_failures_without_losing_event(self):
        class Broken:
            def generate(self, *args, **kwargs):
                raise RuntimeError("model offline")
        with tempfile.TemporaryDirectory() as tmp:
            result = generate_unmatched_events(self.plan, Path(tmp), Broken())
            self.assertIn("model offline", result["events"][0]["generation_error"])
            self.assertTrue(result["generation"]["warnings"])

    def test_ace_step_rest_adapter_submits_polls_and_downloads_music(self):
        class Response:
            def __init__(self, payload):
                self.payload = payload
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return self.payload

        calls = []
        def fake_urlopen(request, timeout=0):
            url = request.full_url
            calls.append((request, timeout))
            if url.endswith("/health"):
                return Response(json.dumps({"data": {"status": "ok", "models_initialized": True,
                    "loaded_model": "acestep-v15-turbo"}}).encode())
            if url.endswith("/release_task"):
                return Response(json.dumps({"data": {"task_id": "task-123"}}).encode())
            if url.endswith("/query_result"):
                payload = {"data": [{"task_id": "task-123", "status": 1,
                    "result": json.dumps([{"file": "/v1/audio?path=score.wav"}])}]}
                return Response(json.dumps(payload).encode())
            if "/v1/audio?" in url:
                return Response(b"RIFF-fake-wav")
            raise AssertionError("Unexpected URL: " + url)

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "score.wav"
            backend = AceStepMusicGenerator(timeout_seconds=3, poll_interval=0)
            with patch("audio.generative.urlopen", side_effect=fake_urlopen):
                result = backend.generate("Cinematic tense orchestral underscore", 45, output, seed=11)
            self.assertEqual(result["status"], "generated")
            self.assertEqual(result["model_license"], "MIT")
            self.assertEqual(output.read_bytes(), b"RIFF-fake-wav")
            submitted = json.loads(calls[0][0].data.decode())
            self.assertEqual(submitted["audio_duration"], 45)
            self.assertEqual(submitted["lyrics"], "[inst]")
            self.assertEqual(submitted["seed"], 11)

    def test_ace_step_refuses_generation_when_model_is_not_initialized_by_default(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return b'{"data":{"status":"ok","models_initialized":false,"loaded_model":"acestep-v15-turbo"}}'
        calls = []
        def fake_urlopen(request, timeout=0):
            calls.append(request.full_url)
            return Response()
        with tempfile.TemporaryDirectory() as tmp:
            backend = AceStepMusicGenerator(timeout_seconds=1, poll_interval=0)
            with patch("audio.generative.urlopen", side_effect=fake_urlopen):
                with self.assertRaisesRegex(RuntimeError, "model weights are not initialized"):
                    backend.generate("A cinematic score", 20, Path(tmp) / "score.wav")
        self.assertEqual(calls, ["http://127.0.0.1:8001/health"])

    def test_ace_step_initialization_requires_explicit_opt_in(self):
        class Response:
            def __init__(self, payload): self.payload = payload
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return self.payload
        calls = []
        def fake_urlopen(request, timeout=0):
            calls.append(request)
            if request.full_url.endswith("/health"):
                payload = {"data": {"status": "ok", "models_initialized": len(calls) > 1,
                                    "loaded_model": "acestep-v15-turbo"}}
                return Response(json.dumps(payload).encode())
            if request.full_url.endswith("/v1/init"):
                return Response(b'{"data":{"status":"initializing"}}')
            if request.full_url.endswith("/release_task"):
                return Response(b'{"data":{"task_id":"task-123"}}')
            if request.full_url.endswith("/query_result"):
                return Response(json.dumps({"data":[{"task_id":"task-123","status":2,"error":"stop after init test"}]}).encode())
            raise AssertionError(request.full_url)
        with tempfile.TemporaryDirectory() as tmp:
            backend = AceStepMusicGenerator(timeout_seconds=2, poll_interval=0,
                                            allow_model_download=True)
            with patch("audio.generative.urlopen", side_effect=fake_urlopen):
                with self.assertRaisesRegex(RuntimeError, "generation failed"):
                    backend.generate("A cinematic score", 20, Path(tmp) / "score.wav")
        self.assertTrue(any(request.full_url.endswith("/v1/init") for request in calls))
        init_request = next(request for request in calls if request.full_url.endswith("/v1/init"))
        self.assertEqual(json.loads(init_request.data), {
            "model": "acestep-v15-turbo", "slot": 1, "init_llm": False
        })

    def test_empty_plan_is_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = generate_unmatched_events({"events": []}, Path(tmp), FakeGenerator())
            self.assertEqual(result["generation"]["generated_count"], 0)


if __name__ == "__main__":
    unittest.main()
