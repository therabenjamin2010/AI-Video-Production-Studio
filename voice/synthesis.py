"""Approved character dialogue synthesis using mock or local Piper TTS backends."""
from __future__ import annotations
import argparse, hashlib, json, re, subprocess, wave
from pathlib import Path
from typing import Any


def _safe(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-").lower() or "item"


def build_dialogue_requests(scenes: list[dict[str, Any]], voice_cast: dict[str, Any],
                            output_dir: str = "build/dialogue_audio",
                            require_approved: bool = True) -> list[dict[str, Any]]:
    """Create one deterministic audio request per dialogue block."""
    by_character: dict[str, dict[str, Any]] = {}
    for assignment in voice_cast.get("assignments", []):
        character_id = assignment.get("character_id")
        profile = assignment.get("voice_profile", {})
        if not character_id or character_id in by_character:
            raise ValueError("voice cast contains a missing or duplicate character_id")
        if require_approved and profile.get("status") != "approved":
            raise ValueError(f"voice profile for {character_id} is not approved")
        if not profile.get("voice_id"):
            raise ValueError(f"voice profile for {character_id} has no stable voice_id")
        by_character[character_id] = profile

    requests, counters = [], {}
    for scene in scenes:
        scene_id = scene.get("scene_id")
        if not scene_id:
            raise ValueError("every scene needs a scene_id")
        for block in scene.get("dialogue_blocks", []):
            character_id, text = block.get("character_id"), block.get("text", "").strip()
            if not text:
                continue
            if character_id not in by_character:
                raise ValueError(f"no approved voice profile for speaking character {character_id}")
            key = (scene_id, character_id)
            counters[key] = counters.get(key, 0) + 1
            profile = by_character[character_id]
            filename = f"{_safe(scene_id)}_{_safe(character_id)}_{counters[key]:03d}.wav"
            requests.append({
                "dialogue_id": f"{_safe(scene_id)}-{_safe(character_id)}-{counters[key]:03d}",
                "project_id": profile.get("project_id"), "scene_id": scene_id,
                "character_id": character_id, "text": text,
                "parenthetical": block.get("parenthetical"),
                "voice_profile_id": profile.get("voice_profile_id"),
                "voice_id": profile["voice_id"], "provider": profile.get("provider"),
                "model_name": profile.get("model_name"),
                "language": profile.get("language", "en-US"),
                "speaking_rate": profile.get("speaking_rate", 1.0),
                "output_file": str(Path(output_dir) / filename), "status": "queued",
            })
    return requests


def synthesize_with_piper(request: dict[str, Any], executable: str = "piper",
                          timeout: int = 180) -> dict[str, Any]:
    """Run local Piper CLI for one dialogue line; requires a local voice model."""
    model = request.get("model_name")
    if not model:
        raise ValueError(f"voice profile {request.get('voice_profile_id')} has no local Piper model path")
    model_path = Path(model)
    if not model_path.is_file() or model_path.stat().st_size == 0:
        raise FileNotFoundError(f"Piper voice model is missing or empty: {model_path}")
    model_sha256 = hashlib.sha256(model_path.read_bytes()).hexdigest()
    output = Path(request["output_file"])
    output.parent.mkdir(parents=True, exist_ok=True)
    rate = float(request.get("speaking_rate", 1.0))
    if not 0.5 <= rate <= 2.0:
        raise ValueError("speaking_rate must be between 0.5 and 2.0")
    command = [executable, "--model", str(model), "--output_file", str(output),
               "--length_scale", str(round(1.0 / rate, 4))]
    try:
        completed = subprocess.run(command, input=request["text"], text=True,
                                   capture_output=True, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        raise RuntimeError(f"Piper executable not found: {executable}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Piper timed out for {request['dialogue_id']}") from exc
    if completed.returncode != 0:
        raise RuntimeError(f"Piper failed for {request['dialogue_id']}: {completed.stderr.strip()}")
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError(f"Piper reported success but no audio file was created: {output}")
    try:
        with wave.open(str(output), "rb") as audio:
            sample_rate = audio.getframerate()
            frames = audio.getnframes()
            channels = audio.getnchannels()
            if sample_rate <= 0 or frames <= 0 or channels <= 0:
                raise RuntimeError("audio file has invalid WAV metadata")
            duration = frames / sample_rate
    except (wave.Error, EOFError) as exc:
        raise RuntimeError(f"Piper output is not a readable WAV file: {output}") from exc
    return {**request, "status": "generated", "audio_file": str(output),
            "duration_seconds": round(duration, 3), "sample_rate": sample_rate,
            "channels": channels, "backend": "piper", "simulated": False,
            "model_file_bytes": model_path.stat().st_size,
            "model_sha256": model_sha256}


def run_synthesis(requests: list[dict[str, Any]], backend: str = "mock",
                  executable: str = "piper", timeout: int = 180) -> dict[str, Any]:
    if backend not in {"mock", "piper"}:
        raise ValueError(f"unsupported TTS backend: {backend}")
    results = []
    for request in requests:
        if backend == "mock":
            results.append({**request, "status": "simulated", "backend": "mock",
                            "simulated": True, "audio_file": None})
        elif backend == "piper":
            results.append(synthesize_with_piper(request, executable, timeout))
        else:
            raise ValueError(f"unsupported TTS backend: {backend}")
    return {"schema_version": "1.0.0", "backend": backend,
            "dialogue_count": len(results),
            "generated_count": sum(x["status"] == "generated" for x in results),
            "simulated_count": sum(x["simulated"] for x in results), "results": results}


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthesize approved screenplay dialogue with local TTS.")
    parser.add_argument("scenes", type=Path)
    parser.add_argument("voice_cast", type=Path)
    parser.add_argument("--backend", choices=("mock", "piper"), default="mock")
    parser.add_argument("--piper-executable", default="piper")
    parser.add_argument("--output-dir", type=Path, default=Path("build/dialogue_audio"))
    parser.add_argument("--manifest", type=Path, default=Path("build/dialogue_audio_manifest.json"))
    parser.add_argument("--allow-unapproved", action="store_true",
                        help="Development only: permit auditioning profiles to build requests.")
    args = parser.parse_args()
    scenes = json.loads(args.scenes.read_text(encoding="utf-8"))
    cast = json.loads(args.voice_cast.read_text(encoding="utf-8"))
    requests = build_dialogue_requests(scenes, cast, str(args.output_dir),
                                       require_approved=not args.allow_unapproved)
    result = run_synthesis(requests, args.backend, args.piper_executable)
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    args.manifest.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Processed {result['dialogue_count']} line(s): {result['generated_count']} audio, "
          f"{result['simulated_count']} simulated.")


if __name__ == "__main__":
    main()
