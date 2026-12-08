"""Prepare a validated, scene-synchronized dialogue and sound-design package."""
from __future__ import annotations

import json
import re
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
