"""Local generative audio adapters (MOSS-SoundEffect v2)."""
from __future__ import annotations

import argparse
import json
import re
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
                 dtype_name: str = "bfloat16", steps: int = 100,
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


def _safe_id(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-").lower() or "audio"


def generate_unmatched_events(
    sound_design_plan: dict[str, Any],
    output_dir: Path,
    backend: AudioGenerator,
    seed: int | None = None,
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
        if kind == "music":
            warnings.append(
                f"{item.get('event_id')}: music remains unmatched; use the separate ACE-Step music backend."
            )
            updated_events.append(item)
            continue
        if kind not in {"sound_effect", "ambience"}:
            updated_events.append(item)
            continue
        duration = min(30.0, max(1.0, float(item.get("duration_seconds", 5.0))))
        prompt = (
            f"Create a clean, natural, production-quality {kind.replace('_', ' ')} recording: "
            f"{item.get('description', 'scene ambience')}. "
            "No speech, no music, no narration, no sound design commentary."
        )
        output_path = output_dir / f"{_safe_id(item.get('event_id', 'event'))}.wav"
        try:
            result = backend.generate(prompt, duration, output_path, seed)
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
    parser.add_argument("--dtype", default="bfloat16")
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    plan = json.loads(args.sound_design_plan.read_text(encoding="utf-8"))
    backend: AudioGenerator = (
        MockAudioGenerator() if args.backend == "mock"
        else MossSoundEffectGenerator(args.model_id, args.device, args.dtype)
    )
    result = generate_unmatched_events(plan, args.output_dir, backend, args.seed)
    args.output_plan.parent.mkdir(parents=True, exist_ok=True)
    args.output_plan.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Generated {} audio file(s); {} warning(s).".format(
        result["generation"]["generated_count"], len(result["generation"]["warnings"])
    ))


if __name__ == "__main__":
    main()
