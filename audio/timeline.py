"""Build a deterministic scene/shot audio timeline from dialogue and sound cues."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


def _slug(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-").lower() or "item"


def _dialogue_id(scene_id: str, character_id: str, index: int) -> str:
    return f"{_slug(scene_id)}-{_slug(character_id)}-{index:03d}"


def _duration(item: dict[str, Any], words_per_minute: float) -> tuple[float, str]:
    actual = item.get("duration_seconds")
    if actual is not None and float(actual) > 0:
        return float(actual), "measured"
    text = item.get("text", "")
    words = len(text.split())
    return max(0.5, words * 60.0 / words_per_minute + 0.25), "estimated"


def build_audio_timeline(
    scenes: list[dict[str, Any]],
    shots: list[dict[str, Any]],
    audio_manifest: dict[str, Any],
    words_per_minute: float = 145.0,
    sound_design_plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Place dialogue and shot sound cues on a sequential project timeline.

    Dialogue is sequenced in screenplay order within each scene. Generated WAV
    durations are preferred; estimated durations are explicitly marked.
    """
    if words_per_minute <= 0:
        raise ValueError("words_per_minute must be positive")

    audio_by_id = {}
    for result in audio_manifest.get("results", []):
        dialogue_id = result.get("dialogue_id")
        if dialogue_id:
            if dialogue_id in audio_by_id:
                raise ValueError(f"duplicate dialogue audio result: {dialogue_id}")
            audio_by_id[dialogue_id] = result

    shots_by_scene: dict[str, list[dict[str, Any]]] = {}
    for shot in shots:
        scene_id = shot.get("scene_id")
        if not scene_id:
            raise ValueError("every shot must have a scene_id")
        shots_by_scene.setdefault(scene_id, []).append(shot)
    for scene_shots in shots_by_scene.values():
        scene_shots.sort(key=lambda x: x.get("order", 0))

    events: list[dict[str, Any]] = []
    warnings: list[str] = []
    scene_cursor = 0.0
    scene_records = []

    for scene in scenes:
        scene_id = scene.get("scene_id")
        if not scene_id:
            raise ValueError("every scene must have a scene_id")
        scene_duration = float(scene.get("estimated_duration_seconds", 0))
        if scene_duration <= 0:
            scene_duration = sum(float(s.get("duration_seconds", 0)) for s in shots_by_scene.get(scene_id, []))
        if scene_duration <= 0:
            raise ValueError(f"scene {scene_id} has no positive duration or shot durations")

        scene_shots = shots_by_scene.get(scene_id, [])
        shot_windows, shot_cursor = [], 0.0
        for shot in scene_shots:
            duration = float(shot.get("duration_seconds", 0))
            if duration <= 0:
                raise ValueError(f"shot {shot.get('shot_id')} has invalid duration")
            shot_windows.append((shot_cursor, shot_cursor + duration, shot))
            shot_cursor += duration
        if shot_windows and abs(shot_cursor - scene_duration) > 0.05:
            warnings.append(
                f"{scene_id}: shot durations total {shot_cursor:.2f}s but scene duration is {scene_duration:.2f}s"
            )

        dialogue_cursor = 0.0
        counters: dict[str, int] = {}
        scene_dialogue_count = 0
        for block in scene.get("dialogue_blocks", []):
            character_id = block.get("character_id")
            text = str(block.get("text", "")).strip()
            if not text:
                continue
            if not character_id:
                raise ValueError(f"{scene_id}: dialogue line has no character_id")
            counters[character_id] = counters.get(character_id, 0) + 1
            dialogue_id = _dialogue_id(scene_id, character_id, counters[character_id])
            audio = audio_by_id.get(dialogue_id, {})
            duration, duration_source = _duration({**block, **audio}, words_per_minute)
            midpoint = dialogue_cursor + duration / 2
            assigned_shot = None
            for start, end, shot in shot_windows:
                if start <= midpoint < end:
                    assigned_shot = shot.get("shot_id")
                    break
            if shot_windows and assigned_shot is None and midpoint <= shot_cursor + 0.05:
                assigned_shot = shot_windows[-1][2].get("shot_id")
            if dialogue_cursor + duration > scene_duration:
                warnings.append(
                    f"{dialogue_id}: dialogue ends at {dialogue_cursor + duration:.2f}s, "
                    f"past scene end {scene_duration:.2f}s"
                )
            events.append({
                "event_id": f"audio-{dialogue_id}", "kind": "dialogue",
                "track_id": f"dialogue-{_slug(character_id)}",
                "scene_id": scene_id, "shot_id": assigned_shot,
                "character_id": character_id, "dialogue_id": dialogue_id,
                "text": text, "audio_file": audio.get("audio_file"),
                "voice_id": audio.get("voice_id"),
                "start_seconds": round(scene_cursor + dialogue_cursor, 3),
                "duration_seconds": round(duration, 3),
                "end_seconds": round(scene_cursor + dialogue_cursor + duration, 3),
                "duration_source": duration_source,
                "status": audio.get("status", "not_generated"),
                "parenthetical": block.get("parenthetical"),
            })
            dialogue_cursor += duration
            scene_dialogue_count += 1

        # Sound cues are planning events only; they do not imply audio assets exist.
        for start, end, shot in shot_windows:
            for cue_index, cue in enumerate(shot.get("sound", []), start=1):
                kind = cue.get("kind")
                if kind not in {"ambience", "sound_effect", "music"}:
                    continue
                events.append({
                    "event_id": f"{_slug(shot.get('shot_id', 'shot'))}-sound-{start}-{cue_index}",
                    "kind": kind, "track_id": f"{kind}-{_slug(scene_id)}",
                    "scene_id": scene_id, "shot_id": shot.get("shot_id"),
                    "asset_id": cue.get("asset_id"),
                    "description": cue.get("description", ""),
                    "start_seconds": round(scene_cursor + start, 3),
                    "duration_seconds": round(end - start, 3),
                    "end_seconds": round(scene_cursor + end, 3),
                    "status": "planned",
                })

        scene_records.append({
            "scene_id": scene_id, "start_seconds": round(scene_cursor, 3),
            "duration_seconds": round(scene_duration, 3),
            "dialogue_duration_seconds": round(dialogue_cursor, 3),
            "dialogue_count": scene_dialogue_count,
        })
        scene_cursor += scene_duration

    if sound_design_plan is not None:
        # Replace cue-only placeholders with matched/unmatched sound-design events.
        events = [event for event in events if event["kind"] == "dialogue"]
        for cue in sound_design_plan.get("events", []):
            item = dict(cue)
            item["track_id"] = "{}-{}".format(item.get("kind", "audio"), _slug(item.get("scene_id", "scene")))
            events.append(item)
        warnings.extend(sound_design_plan.get("warnings", []))

    events.sort(key=lambda x: (x["start_seconds"], x["track_id"], x["event_id"]))
    return {
        "schema_version": "1.0.0", "timeline_type": "audio",
        "duration_seconds": round(scene_cursor, 3),
        "tracks": sorted({event["track_id"] for event in events}),
        "scene_timing": scene_records, "events": events,
        "warnings": warnings,
        "notes": [
            "Dialogue uses measured WAV durations when present; otherwise duration is estimated from text.",
            "Dialogue lines are sequenced in screenplay order; overlaps and performance pauses require editorial review.",
            "Sound-design events use matched local files when a sound-design plan is supplied; otherwise they remain cue plans.",
            "Shot assignment uses the dialogue midpoint and is a timing aid, not lip-sync analysis.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a scene-synchronized audio timeline.")
    parser.add_argument("scenes", type=Path)
    parser.add_argument("shots", type=Path)
    parser.add_argument("audio_manifest", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/audio_timeline.json"))
    parser.add_argument("--words-per-minute", type=float, default=145.0)
    parser.add_argument("--sound-design-plan", type=Path, help="Optional output from audio.sound_design")
    args = parser.parse_args()
    scenes = json.loads(args.scenes.read_text(encoding="utf-8"))
    shots = json.loads(args.shots.read_text(encoding="utf-8"))
    manifest = json.loads(args.audio_manifest.read_text(encoding="utf-8"))
    sound_plan = json.loads(args.sound_design_plan.read_text(encoding="utf-8")) if args.sound_design_plan else None
    timeline = build_audio_timeline(scenes, shots, manifest, args.words_per_minute, sound_plan)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(timeline, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Created {len(timeline['events'])} audio events across "
          f"{len(timeline['scene_timing'])} scenes ({timeline['duration_seconds']:.2f}s).")


if __name__ == "__main__":
    main()
