"""Local generative audio adapters (MOSS-SoundEffect v2)."""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from pathlib import Path
from typing import Any, Protocol


class AudioGenerator(Protocol):
    def generate(self, prompt: str, duration_seconds: float, output_path: Path,
                 seed: int | None = None) -> dict[str, Any]: ...


class MockAudioGenerator:
    """Deterministic test adapter. It never creates an audio file."""
    def generate(self, prompt: str, duration_seconds: float, output_path: Path,
                 seed: int | None = None) -> dict[str, Any]:
        return {
            "status": "simulated", "prompt": prompt,
            "duration_seconds": duration_seconds, "output_file": None,
            "seed": seed, "execution_mode": "mock",
        }


class MossSoundEffectGenerator:
    """MOSS-SoundEffect v2 local inference adapter.

    Install the upstream model in its isolated Python 3.12 environment, then
    make that environment available to the process running this adapter.
    Model weights are downloaded/cached on first use.
    """
    MODEL_ID = "OpenMOSS-Team/MOSS-SoundEffect-v2.0"
    SAMPLE_RATE = 48000

    def __init__(self, model_id: str = MODEL_ID, device: str = "cuda",
                 dtype_name: str = "float16", steps: int = 100,
                 cfg_scale: float = 4.0, sigma_shift: float = 5.0):
        self.model_id = model_id
        self.device = device
        self.dtype_name = dtype_name
        self.steps = steps
        self.cfg_scale = cfg_scale
        self.sigma_shift = sigma_shift
        self._pipeline = None

    def _load(self):
        if self._pipeline is None:
            try:
                import torch
                from moss_soundeffect_v2 import MossSoundEffectPipeline
            except ImportError as exc:
                raise RuntimeError(
                    "MOSS-SoundEffect v2 is not installed. Follow docs/GENERATIVE_AUDIO.md "
                    "in its isolated Python 3.12 environment."
                ) from exc
            dtype = getattr(torch, self.dtype_name, None)
            if dtype is None:
                raise ValueError(f"Unsupported torch dtype: {self.dtype_name}")
            device = self.device
            if device.startswith("cuda") and not torch.cuda.is_available():
                raise RuntimeError("CUDA was requested but is unavailable. Select --device cpu explicitly.")
            self._pipeline = MossSoundEffectPipeline.from_pretrained(
                self.model_id, torch_dtype=dtype, device=device
            )
        return self._pipeline

    def generate(self, prompt: str, duration_seconds: float, output_path: Path,
                 seed: int | None = None) -> dict[str, Any]:
        if not prompt.strip():
            raise ValueError("generation prompt cannot be empty")
        if not 0 < duration_seconds <= 30:
            raise ValueError("MOSS-SoundEffect supports durations from >0 to 30 seconds")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        pipe = self._load()
        kwargs = {
            "prompt": prompt,
            "seconds": round(float(duration_seconds), 1),
            "num_inference_steps": self.steps,
            "cfg_scale": self.cfg_scale,
            "sigma_shift": self.sigma_shift,
        }
        if seed is not None:
            kwargs["seed"] = int(seed)
        audio = pipe(**kwargs)
        pipe.save_audio(audio, str(output_path))
        if not output_path.is_file() or output_path.stat().st_size == 0:
            raise RuntimeError("MOSS pipeline returned without writing a non-empty audio file")
        return {
            "status": "generated", "prompt": prompt,
            "duration_seconds": round(float(duration_seconds), 1),
            "output_file": str(output_path), "sample_rate": self.SAMPLE_RATE,
            "seed": seed, "model_id": self.model_id,
            "model_license": "Apache-2.0",
            "execution_mode": "local_model_inference",
        }



class AceStepMusicGenerator:
    """ACE-Step 1.5 local REST adapter for instrumental background scores."""
    MODEL_ID = "acestep-v15-turbo"

    def __init__(self, base_url="http://127.0.0.1:8001", model_id=MODEL_ID,
                 api_key=None, timeout_seconds=1800, poll_interval=3.0,
                 inference_steps=8, allow_model_download=False):
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.poll_interval = poll_interval
        self.inference_steps = inference_steps
        self.allow_model_download = bool(allow_model_download)

    def _ensure_model_ready(self):
        health = self._request_json("/health")
        if not isinstance(health, dict):
            raise RuntimeError("ACE-Step health endpoint returned an unexpected response.")
        if health.get("models_initialized") is True:
            loaded = health.get("loaded_model")
            if loaded and loaded != self.model_id:
                raise RuntimeError(
                    f"ACE-Step has model {loaded!r} loaded, not requested model {self.model_id!r}."
                )
            return
        if not self.allow_model_download:
            raise RuntimeError(
                "ACE-Step API is running but model weights are not initialized. "
                "Initialize the model explicitly after checking disk/RAM/VRAM, or enable "
                "allow_model_download for this generation request."
            )
        self._request_json("/v1/init", {
            "model": self.model_id, "slot": 1, "init_llm": False
        })
        deadline = time.monotonic() + min(self.timeout_seconds, 900)
        while time.monotonic() < deadline:
            health = self._request_json("/health")
            if isinstance(health, dict) and health.get("models_initialized") is True:
                loaded = health.get("loaded_model")
                if loaded and loaded != self.model_id:
                    raise RuntimeError(
                        f"ACE-Step initialized {loaded!r}, not requested model {self.model_id!r}."
                    )
                return
            time.sleep(self.poll_interval)
        raise TimeoutError("ACE-Step model initialization did not become ready within 15 minutes.")

    def _request_json(self, path, payload=None):
        headers = {"Accept": "application/json"}
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        try:
            with urlopen(Request(self.base_url + path, data=data, headers=headers), timeout=60) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError("ACE-Step API request failed at {}: {}".format(path, exc)) from exc
        if result.get("error"):
            raise RuntimeError("ACE-Step API error: {}".format(result["error"]))
        return result.get("data", result)

    def generate(self, prompt, duration_seconds, output_path, seed=None):
        if not prompt.strip():
            raise ValueError("music prompt cannot be empty")
        requested_duration = min(600.0, max(10.0, float(duration_seconds)))
        output_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_model_ready()
        payload = {
            "prompt": prompt, "lyrics": "[inst]", "thinking": False,
            "audio_duration": requested_duration, "audio_format": "wav",
            "task_type": "text2music", "model": self.model_id,
            "inference_steps": self.inference_steps,
            "use_random_seed": seed is None,
        }
        if seed is not None:
            payload["seed"] = int(seed)
        created = self._request_json("/release_task", payload)
        task_id = created.get("task_id")
        if not task_id:
            raise RuntimeError("ACE-Step did not return a task_id")
        deadline = time.monotonic() + self.timeout_seconds
        task = None
        while time.monotonic() < deadline:
            queried = self._request_json("/query_result", {"task_id_list": [task_id]})
            rows = queried if isinstance(queried, list) else queried.get("data", [])
            if isinstance(rows, dict):
                rows = [rows]
            task = next((row for row in rows if row.get("task_id") == task_id), None)
            if task is not None:
                status = int(task.get("status", 0))
                if status == 1:
                    break
                if status == 2:
                    raise RuntimeError("ACE-Step generation failed: {}".format(task.get("error", task.get("result", "unknown error"))))
            time.sleep(self.poll_interval)
        else:
            raise TimeoutError("ACE-Step task {} timed out".format(task_id))
        raw_result = task.get("result", [])
        if isinstance(raw_result, str):
            raw_result = json.loads(raw_result)
        if isinstance(raw_result, dict):
            raw_result = [raw_result]
        if not raw_result or not raw_result[0].get("file"):
            raise RuntimeError("ACE-Step completed but returned no audio file")
        file_url = urljoin(self.base_url + "/", raw_result[0]["file"])
        base_parts, file_parts = urlsplit(self.base_url), urlsplit(file_url)
        if file_parts.netloc and (file_parts.scheme, file_parts.netloc) != (base_parts.scheme, base_parts.netloc):
            raise RuntimeError("ACE-Step returned an audio URL on an unexpected host")
        headers = {"Authorization": "Bearer " + self.api_key} if self.api_key else {}
        try:
            with urlopen(Request(file_url, headers=headers), timeout=120) as response:
                output_path.write_bytes(response.read())
        except (HTTPError, URLError, TimeoutError) as exc:
            raise RuntimeError("Could not download ACE-Step audio: {}".format(exc)) from exc
        if not output_path.is_file() or output_path.stat().st_size == 0:
            raise RuntimeError("ACE-Step returned an empty audio file")
        return {
            "status": "generated", "prompt": prompt,
            "duration_seconds": requested_duration, "output_file": str(output_path),
            "sample_rate": 48000, "seed": seed, "model_id": self.model_id,
            "model_license": "MIT", "task_id": task_id,
            "execution_mode": "local_model_inference",
        }


def _safe_id(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-").lower() or "audio"


def generate_unmatched_events(
    sound_design_plan: dict[str, Any],
    output_dir: Path,
    backend: AudioGenerator,
    seed: int | None = None,
    music_backend: AudioGenerator | None = None,
) -> dict[str, Any]:
    """Generate missing SFX/ambience events and preserve already matched assets.

    Music events are deliberately not sent to MOSS-SoundEffect: it is an SFX
    model, not a full-length cinematic music composer.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    results, warnings = [], []
    updated_events = []
    for event in sound_design_plan.get("events", []):
        item = dict(event)
        if item.get("status") != "unmatched":
            updated_events.append(item)
            continue
        kind = item.get("kind")
        if kind == "music" and music_backend is None:
            warnings.append(
                f"{item.get('event_id')}: music remains unmatched; configure the ACE-Step music backend."
            )
            updated_events.append(item)
            continue
        if kind not in {"sound_effect", "ambience", "music"}:
            updated_events.append(item)
            continue
        active_backend = music_backend if kind == "music" else backend
        duration = float(item.get("duration_seconds", 5.0))
        if kind != "music":
            duration = min(30.0, max(1.0, duration))
        if kind == "music":
            prompt = (
                "Instrumental cinematic background score for a film scene: "
                + str(item.get("description", "cinematic underscore"))
                + ". No vocals, no lyrics, no spoken words, no sound effects. "
                "Create a coherent, emotionally appropriate score with a clear musical texture."
            )
        else:
            prompt = (
                "Create a clean, natural, production-quality "
                + kind.replace("_", " ") + " recording: "
                + str(item.get("description", "scene ambience"))
                + ". No speech, no music, no narration, no sound design commentary."
            )
        output_path = output_dir / f"{_safe_id(item.get('event_id', 'event'))}.wav"
        try:
            result = active_backend.generate(prompt, duration, output_path, seed)
            results.append({"event_id": item.get("event_id"), **result})
            if result.get("status") == "generated" and result.get("output_file"):
                item.update({
                    "audio_file": result["output_file"],
                    "status": "generated",
                    "generation_backend": result.get("model_id", "local"),
                    "generation_prompt": prompt,
                    "sample_rate": result.get("sample_rate"),
                })
            elif result.get("status") == "simulated":
                item["status"] = "simulated"
        except Exception as exc:
            item["generation_error"] = str(exc)
            warnings.append(f"{item.get('event_id')}: generation failed: {exc}")
        updated_events.append(item)

    output = dict(sound_design_plan)
    output["events"] = updated_events
    output["generation"] = {
        "backend": "moss_soundeffect_v2" if isinstance(backend, MossSoundEffectGenerator) else "injected",
        "music_backend": "ace_step_1_5" if isinstance(music_backend, AceStepMusicGenerator) else ("injected" if music_backend else None),
        "generated_count": sum(x.get("status") == "generated" for x in updated_events),
        "simulated_count": sum(x.get("status") == "simulated" for x in updated_events),
        "warnings": warnings,
        "notes": [
            "MOSS-SoundEffect v2 is used only for sound effects and ambience, not cinematic music.",
            "Generated audio must be listened to and approved before final release.",
        ],
    }
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate missing sound effects and ambience with local MOSS-SoundEffect v2.")
    parser.add_argument("sound_design_plan", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("build/generated_audio"))
    parser.add_argument("--output-plan", type=Path, default=Path("build/generated_sound_design_plan.json"))
    parser.add_argument("--backend", choices=("moss", "mock"), default="moss")
    parser.add_argument("--model-id", default=MossSoundEffectGenerator.MODEL_ID)
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--dtype", default="float16")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--music-backend", choices=("none", "acestep", "mock"), default="none")
    parser.add_argument("--acestep-server", default="http://127.0.0.1:8001")
    parser.add_argument("--acestep-model", default=AceStepMusicGenerator.MODEL_ID)
    parser.add_argument("--acestep-api-key", default=os.environ.get("ACE_STEP_API_KEY"))
    parser.add_argument("--allow-acestep-model-download", action="store_true",
                        help="Explicitly permit ACE-Step to initialize/download model weights.")
    parser.add_argument("--timeout", type=float, default=1800)
    args = parser.parse_args()
    plan = json.loads(args.sound_design_plan.read_text(encoding="utf-8"))
    backend: AudioGenerator = (
        MockAudioGenerator() if args.backend == "mock"
        else MossSoundEffectGenerator(args.model_id, args.device, args.dtype)
    )
    music_backend = None
    if args.music_backend == "mock":
        music_backend = MockAudioGenerator()
    elif args.music_backend == "acestep":
        music_backend = AceStepMusicGenerator(
            args.acestep_server, args.acestep_model, args.acestep_api_key,
            timeout_seconds=args.timeout,
            allow_model_download=args.allow_acestep_model_download,
        )
    result = generate_unmatched_events(plan, args.output_dir, backend, args.seed, music_backend)
    args.output_plan.parent.mkdir(parents=True, exist_ok=True)
    args.output_plan.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Generated {} audio file(s); {} warning(s).".format(
        result["generation"]["generated_count"], len(result["generation"]["warnings"])
    ))


if __name__ == "__main__":
    main()
