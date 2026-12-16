import json
import tempfile
import unittest
import math
import shutil
import struct
import wave
from unittest.mock import patch
from audio.generative import AceStepMusicGenerator
from pathlib import Path
from audio.generative import MockAudioGenerator, generate_unmatched_events
from audio.sound_design import build_sound_design_plan
from audio.timeline import build_audio_timeline
from audio.mixer import render_timeline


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
            submitted = json.loads(calls[1][0].data.decode())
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

    def test_sound_design_generation_timeline_and_mix_pipeline(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("FFmpeg is not installed in this test environment")

        class WavGenerator:
            def generate(self, prompt, duration_seconds, output_path, seed=None):
                output_path.parent.mkdir(parents=True, exist_ok=True)
                rate = 48000
                frames = int(rate * 0.5)
                with wave.open(str(output_path), "wb") as wav:
                    wav.setnchannels(2)
                    wav.setsampwidth(2)
                    wav.setframerate(rate)
                    samples = bytearray()
                    for index in range(frames):
                        value = int(32767 * 0.08 * math.sin(2 * math.pi * 440 * index / rate))
                        samples.extend(struct.pack("<hh", value, value))
                    wav.writeframes(samples)
                return {"status": "generated", "output_file": str(output_path),
                        "duration_seconds": duration_seconds, "model_id": "test-audio-model",
                        "sample_rate": rate}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dialogue = root / "dialogue.wav"
            WavGenerator().generate("Narrator dialogue", 1.0, dialogue)
            scenes = [{
                "scene_id": "scene-001", "slugline": "INT. HOUSE - NIGHT",
                "summary": "A tense discovery as the door opens.",
                "estimated_duration_seconds": 3.0,
                "dialogue_blocks": [{"character_id": "narrator", "text": "The door slowly opened.",
                                    "duration_seconds": 1.0}],
            }]
            shots = [{
                "scene_id": "scene-001", "shot_id": "shot-001", "order": 1,
                "duration_seconds": 3.0, "visual_action": "A character slowly opens a wooden door.",
                "sound": [],
            }]
            sound_plan = build_sound_design_plan(scenes, shots, {"assets": []})
            generated = generate_unmatched_events(
                sound_plan, root / "generated",
                WavGenerator(), seed=13, music_backend=WavGenerator()
            )
            self.assertEqual(generated["generation"]["generated_count"], 2)
            manifest = {"results": [{
                "dialogue_id": "scene-001-narrator-001", "audio_file": str(dialogue),
                "duration_seconds": 1.0, "voice_id": "test-narrator", "status": "generated"
            }]}
            timeline = build_audio_timeline(scenes, shots, manifest, sound_design_plan=generated)
            self.assertTrue(any(event["kind"] == "dialogue" for event in timeline["events"]))
            self.assertTrue(any(event["kind"] == "music" and event["status"] == "generated"
                                for event in timeline["events"]))
            mixed = render_timeline(timeline, root / "final_audio.wav", strict_assets=True)
            self.assertEqual(mixed["status"], "rendered")
            with wave.open(str(root / "final_audio.wav"), "rb") as audio:
                self.assertEqual(audio.getframerate(), 48000)
                self.assertEqual(audio.getnchannels(), 2)
                self.assertGreater(audio.getnframes(), 0)


    def test_procedural_audio_creates_readable_deterministic_wav(self):
        import hashlib
        from audio.generative import ProceduralAudioGenerator
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            backend = ProceduralAudioGenerator(sample_rate=16000)
            first = root / "rain-a.wav"
            second = root / "rain-b.wav"
            result = backend.generate("steady rain and water droplets", 1.25, first, seed=23)
            backend.generate("steady rain and water droplets", 1.25, second, seed=23)
            self.assertEqual(result["execution_mode"], "procedural_synthesis")
            self.assertEqual(result["audio_kind"], "rain")
            self.assertEqual(result["sample_rate"], 16000)
            self.assertEqual(hashlib.sha256(first.read_bytes()).digest(),
                             hashlib.sha256(second.read_bytes()).digest())
            with wave.open(str(first), "rb") as wav:
                self.assertEqual(wav.getnchannels(), 1)
                self.assertEqual(wav.getframerate(), 16000)
                self.assertEqual(wav.getsampwidth(), 2)
                self.assertEqual(wav.getnframes(), 20000)
                samples = wav.readframes(wav.getnframes())
                self.assertTrue(any(samples))

    def test_procedural_audio_rejects_invalid_duration_and_prompt(self):
        from audio.generative import ProceduralAudioGenerator
        backend = ProceduralAudioGenerator()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "prompt"):
                backend.generate(" ", 1, Path(tmp) / "bad.wav")
            with self.assertRaisesRegex(ValueError, "duration_seconds"):
                backend.generate("rain", float("nan"), Path(tmp) / "bad.wav")

    def test_empty_plan_is_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = generate_unmatched_events({"events": []}, Path(tmp), FakeGenerator())
            self.assertEqual(result["generation"]["generated_count"], 0)



    def test_moss_hard_gate_rejects_insufficient_disk_before_model_load(self):
        from types import SimpleNamespace
        from audio.generative import MossSoundEffectGenerator
        fake_torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: True), float16=object())
        generator = MossSoundEffectGenerator(working_dir=".")
        with patch("audio.generative.shutil.disk_usage", return_value=SimpleNamespace(free=int(12.16 * 1024**3))):
            with self.assertRaisesRegex(RuntimeError, "hard minimum is 11.50 GiB"):
                generator._validate_runtime(fake_torch)

    def test_moss_hard_gate_rejects_missing_cuda_and_non_fp16(self):
        from types import SimpleNamespace
        from audio.generative import MossSoundEffectGenerator
        no_cuda = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False), float16=object())
        with self.assertRaisesRegex(RuntimeError, "CUDA is unavailable"):
            MossSoundEffectGenerator(working_dir=".")._validate_runtime(no_cuda)
        cuda = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: True), bfloat16=object())
        with self.assertRaisesRegex(RuntimeError, "requires FP16"):
            MossSoundEffectGenerator(dtype_name="bfloat16", working_dir=".")._validate_runtime(cuda)

    def test_moss_hard_gate_allows_fp16_cuda_with_required_disk(self):
        from types import SimpleNamespace
        from audio.generative import MossSoundEffectGenerator
        dtype = object()
        fake_torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: True), float16=dtype)
        generator = MossSoundEffectGenerator(working_dir=".")
        with patch("audio.generative.shutil.disk_usage", return_value=SimpleNamespace(free=int(14 * 1024**3))):
            self.assertIs(generator._validate_runtime(fake_torch), dtype)


if __name__ == "__main__":
    unittest.main()
