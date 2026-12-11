"""Prepare a validated, scene-synchronized dialogue and sound-design package."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from audio.sound_design import build_sound_design_plan
from audio.timeline import build_audio_timeline


def _project_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise ValueError("project_id must use 1-64 safe letters, numbers, underscores or hyphens")
    return value


def _inside(root: Path, value: str, label: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute() or not value.strip():
        raise ValueError(f"{label} must be a non-empty project-relative path")
    resolved = (root / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"{label} escapes the project root")
    return resolved


def _read_json(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise ValueError(f"{label} does not exist: {path.name}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{label} must contain a JSON object")
    return data



def generate_audio_package(root: str | Path, project_id: str,
                           sound_design_plan_file: str,
                           backend_name: str = "mock",
                           music_backend_name: str = "none",
                           output_dir: str | None = None,
                           acestep_server: str = "http://127.0.0.1:8001",
                           seed: int | None = None,
                           dialogue_manifest_file: str | None = None,
                           moss_python: str = "") -> dict[str, Any]:
    """Generate unmatched audio from a prepared plan and refresh the film timeline.

    Real model inference is opt-in. Mock mode never downloads models or creates
    audio files. All input/output paths remain inside the Studio root.
    """
    root = Path(root).resolve()
    project_id = _project_id(project_id)
    plan_path = _inside(root, sound_design_plan_file, "sound-design plan")
    plan = _read_json(plan_path, "sound-design plan")
    if backend_name not in {"mock", "moss"}:
        raise ValueError("backend_name must be 'mock' or 'moss'")
    if music_backend_name not in {"none", "mock", "acestep"}:
        raise ValueError("music_backend_name must be 'none', 'mock' or 'acestep'")
    if music_backend_name == "acestep":
        from urllib.parse import urlsplit
        import ipaddress
        parsed = urlsplit(acestep_server)
        try:
            loopback = parsed.hostname == "localhost" or (
                parsed.hostname is not None and ipaddress.ip_address(parsed.hostname).is_loopback
            )
        except ValueError:
            loopback = False
        if parsed.scheme != "http" or not loopback or parsed.username or parsed.password:
            raise ValueError("ACE-Step must use a plain HTTP localhost/loopback URL")

    relative_output = output_dir or f"build/scene-to-shot/{project_id}/generated_audio"
    audio_dir = _inside(root, relative_output, "generated audio output")
    plan_out = plan_path.with_name("generated_sound_design_plan.json")
    if backend_name == "moss":
        executable = moss_python.strip() or sys.executable
        resolved_executable = shutil.which(executable)
        if not resolved_executable and Path(executable).is_file():
            resolved_executable = str(Path(executable).resolve())
        if not resolved_executable:
            raise ValueError(f"MOSS Python executable was not found: {executable}")
        command = [
            resolved_executable, "-m", "audio.generative", str(plan_path),
            "--backend", "moss", "--music-backend", music_backend_name,
            "--output-dir", str(audio_dir), "--output-plan", str(plan_out),
            "--acestep-server", acestep_server,
        ]
        if seed is not None:
            command.extend(["--seed", str(seed)])
        completed = subprocess.run(command, cwd=root, capture_output=True, text=True,
                                   timeout=7200, check=False)
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "Audio generator failed").strip()
            raise RuntimeError(detail[-1800:])
        generated = _read_json(plan_out, "generated sound-design plan")
    else:
        from audio.generative import AceStepMusicGenerator, MockAudioGenerator, generate_unmatched_events
        backend = MockAudioGenerator()
        music_backend = None
        if music_backend_name == "mock":
            music_backend = MockAudioGenerator()
        elif music_backend_name == "acestep":
            music_backend = AceStepMusicGenerator(base_url=acestep_server)
        generated = generate_unmatched_events(plan, audio_dir, backend, seed, music_backend)
        generated["generation"]["backend"] = backend_name
        generated["generation"]["music_backend"] = music_backend_name
        plan_out.write_text(json.dumps(generated, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")

    package_path = _inside(root, f"build/scene-to-shot/{project_id}/production_package.json", "production package")
    package = _read_json(package_path, "production package")
    dialogue_manifest: dict[str, Any] = {"results": []}
    if dialogue_manifest_file:
        dialogue_path = _inside(root, dialogue_manifest_file, "dialogue manifest")
        dialogue_manifest = _read_json(dialogue_path, "dialogue manifest")
    timeline = build_audio_timeline(package.get("scenes", []), package.get("shots", []),
                                    dialogue_manifest, sound_design_plan=generated)
    timeline_path = _inside(root, f"build/scene-to-shot/{project_id}/audio_timeline.json", "audio timeline")
    timeline_path.write_text(json.dumps(timeline, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    return {
        "status": "generated" if generated["generation"]["generated_count"] else
                  ("simulated" if generated["generation"]["simulated_count"] else "incomplete"),
        "project_id": project_id,
        "sound_design_plan_file": str(plan_out.relative_to(root)),
        "audio_timeline_file": str(timeline_path.relative_to(root)),
        "generation": generated["generation"],
        "real_audio_generated": generated["generation"]["generated_count"] > 0,
        "notes": ["Generated clips are candidates and require listening approval.",
                  "Mock mode is a wiring test; it does not create audio files."],
    }


def prepare_audio_package(root: str | Path, project_id: str,
                          catalog_file: str = "audio/audio_catalog.json",
                          dialogue_manifest_file: str | None = None) -> dict[str, Any]:
    """Match only verified-license local SFX/music and bind generated dialogue WAVs.

    This creates plans and validates existing audio. It does not synthesize or download audio.
    """
    root = Path(root).resolve()
    project_id = _project_id(project_id)
    package_path = _inside(root, f"build/scene-to-shot/{project_id}/production_package.json", "production package")
    package = _read_json(package_path, "production package")
    if package.get("project", {}).get("project_id") != project_id:
        raise ValueError("production package project identity does not match")

    catalog_path = _inside(root, catalog_file, "audio catalog")
    catalog = _read_json(catalog_path, "audio catalog")
    sound_plan = build_sound_design_plan(package.get("scenes", []), package.get("shots", []), catalog)
    for event in sound_plan.get("events", []):
        audio_file = event.get("audio_file")
        if not audio_file:
            continue
        asset_path = _inside(root, str(audio_file), "sound-design asset")
        if not asset_path.is_file() or asset_path.stat().st_size == 0:
            raise ValueError(f"matched audio asset is missing or empty: {event.get('asset_id')}")
        event["audio_file"] = str(asset_path.relative_to(root))

    audio_manifest: dict[str, Any] = {"results": []}
    manifest_path_relative = None
    if dialogue_manifest_file:
        manifest_path = _inside(root, dialogue_manifest_file, "dialogue manifest")
        audio_manifest = _read_json(manifest_path, "dialogue manifest")
        manifest_path_relative = str(manifest_path.relative_to(root))
        for result in audio_manifest.get("results", []):
            audio_file = result.get("audio_file")
            if result.get("status") in {"generated", "succeeded"} and audio_file:
                wav_path = _inside(root, str(audio_file), "dialogue audio")
                if not wav_path.is_file() or wav_path.stat().st_size == 0:
                    raise ValueError(f"generated dialogue audio is missing or empty: {result.get('dialogue_id')}")
                result["audio_file"] = str(wav_path.relative_to(root))

    timeline = build_audio_timeline(package.get("scenes", []), package.get("shots", []),
                                    audio_manifest, sound_design_plan=sound_plan)
    # Voice assignments are surfaced per character; conflicting voices are not silently hidden.
    voices: dict[str, set[str]] = {}
    for event in timeline.get("events", []):
        if event.get("kind") == "dialogue" and event.get("voice_id"):
            voices.setdefault(event.get("character_id", "unknown"), set()).add(event["voice_id"])
    voice_assignments = {character: sorted(ids) for character, ids in sorted(voices.items())}
    output_dir = _inside(root, f"build/scene-to-shot/{project_id}", "audio package output")
    output_dir.mkdir(parents=True, exist_ok=True)
    sound_out = output_dir / "sound_design_plan.json"
    timeline_out = output_dir / "audio_timeline.json"
    sound_out.write_text(json.dumps(sound_plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    timeline_out.write_text(json.dumps(timeline, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    matched_dialogue = sum(1 for e in timeline["events"] if e.get("kind") == "dialogue" and e.get("audio_file"))
    missing_dialogue = sum(1 for e in timeline["events"] if e.get("kind") == "dialogue" and not e.get("audio_file"))
    return {
        "status": "ready_for_audio_review",
        "project_id": project_id,
        "sound_design_plan_file": str(sound_out.relative_to(root)),
        "audio_timeline_file": str(timeline_out.relative_to(root)),
        "dialogue_manifest_file": manifest_path_relative,
        "summary": {
            "dialogue_lines": sum(e.get("kind") == "dialogue" for e in timeline["events"]),
            "dialogue_audio_files_verified": matched_dialogue,
            "dialogue_audio_missing": missing_dialogue,
            "matched_sound_assets": sound_plan.get("matched_count", 0),
            "unmatched_sound_cues": sound_plan.get("unmatched_count", 0),
            "voice_assignments": voice_assignments,
        },
        "warnings": timeline.get("warnings", []),
        "real_audio_generated": False,
        "notes": [
            "This step only validates and schedules existing local audio assets.",
            "Dialogue voice IDs are preserved from the supplied synthesis manifest.",
            "Only catalog assets marked license_status=verified are eligible for automatic matching.",
            "No audio is generated or downloaded by this step.",
        ],
    }
