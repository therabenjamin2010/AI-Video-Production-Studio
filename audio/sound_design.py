"""Match licensed local sound assets to screenplay scenes and storyboard shots."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

_WORDS = re.compile(r"[a-z0-9]+")

MOOD_RULES = {
    "tense": ("danger", "threat", "fear", "suspense", "nervous", "chase", "panic", "dark"),
    "sad": ("grief", "cry", "loss", "death", "lonely", "悲", "sad", "tears"),
    "romantic": ("love", "kiss", "romance", "intimate", "tender"),
    "joyful": ("celebrate", "happy", "laugh", "joy", "wedding", "victory"),
    "mysterious": ("strange", "mystery", "secret", "unknown", "shadow", "discover"),
    "peaceful": ("calm", "quiet", "serene", "gentle", "rest", "sunrise"),
    "epic": ("battle", "war", "hero", "massive", "journey", " triumph", "epic"),
}

EFFECT_RULES = (
    (("footstep", "walk", "walking", "run", "running"), "footsteps", "sound_effect"),
    (("door", "opens", "slams", "knock", "knocking"), "door movement", "sound_effect"),
    (("rain", "storm", "thunder", "lightning"), "rain and storm", "ambience"),
    (("car", "vehicle", "engine", "motorcycle", "truck", "driving"), "vehicle engine", "sound_effect"),
    (("gun", "shoot", "shot fired", "rifle"), "gunshot", "sound_effect"),
    (("glass", "shatter", "breaks", "smash"), "breaking glass", "sound_effect"),
    (("wind", "breeze", "gust"), "wind", "ambience"),
    (("fire", "flames", "burning", "crackle"), "fire crackling", "ambience"),
    (("water", "splash", "river", "ocean", "waves"), "water movement", "ambience"),
)

def _tokens(value: str) -> set[str]:
    return set(_WORDS.findall(value.lower()))

def infer_scene_mood(scene: dict[str, Any]) -> str:
    text = " ".join(str(scene.get(key, "")) for key in ("slugline", "summary", "action", "mood", "genre"))
    words = _tokens(text)
    scores = {mood: len(words.intersection(_tokens(" ".join(keys)))) for mood, keys in MOOD_RULES.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else "neutral"

def _score(query: str, asset: dict[str, Any]) -> float:
    query_tokens = _tokens(query)
    metadata = " ".join([
        str(asset.get("asset_id", "")), str(asset.get("description", "")),
        " ".join(asset.get("tags", [])), " ".join(asset.get("moods", [])),
        " ".join(asset.get("genres", [])),
    ])
    asset_tokens = _tokens(metadata)
    overlap = len(query_tokens & asset_tokens)
    lexical = overlap / max(1, len(query_tokens))
    mood_bonus = 0.35 if set(_tokens(query)).intersection(_tokens(" ".join(asset.get("moods", [])))) else 0.0
    return round(min(1.0, lexical + mood_bonus), 4)

def _best_asset(kind: str, query: str, catalog: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, float]:
    candidates = [a for a in catalog if a.get("kind") == kind
                  and a.get("license_status") == "verified"
                  and a.get("path") and isinstance(a.get("path"), str)]
    ranked = sorted((( _score(query, a), a) for a in candidates),
                    key=lambda pair: (-pair[0], pair[1].get("asset_id", "")))
    if not ranked:
        return None, 0.0
    score, asset = ranked[0]
    return (asset, score) if score > 0 else (None, 0.0)

def _infer_effects(text: str) -> list[tuple[str, str]]:
    words = _tokens(text)
    found = []
    for keywords, description, kind in EFFECT_RULES:
        if any(_tokens(keyword).issubset(words) for keyword in keywords):
            found.append((kind, description))
    return found

def build_sound_design_plan(
    scenes: list[dict[str, Any]],
    shots: list[dict[str, Any]],
    catalog_data: dict[str, Any],
    minimum_match_score: float = 0.08,
    asset_root: str | Path | None = None,
) -> dict[str, Any]:
    """Select verified local assets and create scene/shot-aligned audio events.

    No audio is generated or downloaded. Catalog entries must point to files the
    user already has and must declare a verified license.
    """
    if not 0 <= minimum_match_score <= 1:
        raise ValueError("minimum_match_score must be between 0 and 1")
    catalog = catalog_data.get("assets")
    if not isinstance(catalog, list):
        raise ValueError("catalog must contain an assets list")
    catalog = [dict(asset) if isinstance(asset, dict) else asset for asset in catalog]
    seen = set()
    root = Path(asset_root).resolve() if asset_root is not None else None
    for asset in catalog:
        if not isinstance(asset, dict) or not asset.get("asset_id"):
            raise ValueError("every catalog asset must be an object with asset_id")
        if asset["asset_id"] in seen:
            raise ValueError(f"duplicate catalog asset_id: {asset['asset_id']}")
        seen.add(asset["asset_id"])
        if asset.get("kind") not in {"sound_effect", "ambience", "music"}:
            raise ValueError(f"unsupported audio asset kind: {asset.get('kind')}")
        if root is not None and asset.get("license_status") == "verified":
            raw_path = asset.get("path")
            if not isinstance(raw_path, str) or not raw_path.strip():
                raise ValueError(f"verified asset {asset['asset_id']} needs a file path")
            candidate = Path(raw_path)
            resolved = (candidate if candidate.is_absolute() else root / candidate).resolve()
            try:
                resolved.relative_to(root)
            except ValueError as exc:
                raise ValueError(f"asset {asset['asset_id']} path escapes asset_root") from exc
            if not resolved.is_file():
                raise ValueError(f"verified asset file does not exist: {asset['asset_id']} ({resolved})")
            asset["path"] = str(resolved)

    if not isinstance(scenes, list) or not isinstance(shots, list):
        raise ValueError("scenes and shots must be lists")
    scene_ids = [scene.get("scene_id") for scene in scenes if isinstance(scene, dict)]
    if len(scene_ids) != len(scenes) or any(not item for item in scene_ids):
        raise ValueError("every scene must be an object with scene_id")
    if len(set(scene_ids)) != len(scene_ids):
        raise ValueError("duplicate scene_id in sound-design input")
    known_scene_ids = set(scene_ids)
    shots_by_scene: dict[str, list[dict[str, Any]]] = {}
    seen_shot_ids = set()
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError("every shot must be an object")
        scene_id = shot.get("scene_id")
        shot_id = shot.get("shot_id")
        if not scene_id:
            raise ValueError("every shot must have scene_id")
        if scene_id not in known_scene_ids:
            raise ValueError(f"shot {shot_id or '<unknown>'} references unknown scene_id: {scene_id}")
        if not isinstance(shot_id, str) or not shot_id.strip():
            raise ValueError("every shot must have a non-empty shot_id")
        if shot_id in seen_shot_ids:
            raise ValueError(f"duplicate shot_id in sound-design input: {shot_id}")
        seen_shot_ids.add(shot_id)
        shots_by_scene.setdefault(scene_id, []).append(shot)
    for items in shots_by_scene.values():
        items.sort(key=lambda item: item.get("order", 0))

    events, warnings, scene_rows = [], [], []
    cursor = 0.0
    for scene in scenes:
        scene_id = scene.get("scene_id")
        if not scene_id:
            raise ValueError("every scene must have scene_id")
        scene_shots = shots_by_scene.get(scene_id, [])
        duration = float(scene.get("estimated_duration_seconds") or
                         sum(float(s.get("duration_seconds", 0)) for s in scene_shots))
        if duration <= 0:
            raise ValueError(f"scene {scene_id} has no positive duration")
        shot_total = sum(float(s.get("duration_seconds", 0)) for s in scene_shots)
        if shot_total - duration > 0.001:
            raise ValueError(
                f"scene {scene_id} duration ({duration:.3f}s) is shorter than its "
                f"shot timeline ({shot_total:.3f}s)"
            )
        mood = infer_scene_mood(scene)
        scene_text = " ".join(str(scene.get(k, "")) for k in ("slugline", "summary", "action"))
        music_query = f"{mood} background score {scene_text}"
        music, music_score = _best_asset("music", music_query, catalog)
        if music and music_score >= minimum_match_score:
            events.append({
                "event_id": f"music-{scene_id}", "kind": "music", "scene_id": scene_id,
                "shot_id": None, "asset_id": music["asset_id"], "audio_file": music["path"],
                "description": f"{mood} scene score", "mood": mood, "match_score": music_score,
                "start_seconds": round(cursor, 3), "duration_seconds": round(duration, 3),
                "end_seconds": round(cursor + duration, 3), "status": "matched",
                "license": music.get("license_name", ""), "attribution": music.get("attribution", ""),
            })
        else:
            warnings.append(f"{scene_id}: no verified background-music match for mood '{mood}'")
            events.append({
                "event_id": f"music-{scene_id}", "kind": "music", "scene_id": scene_id,
                "shot_id": None, "description": f"{mood} scene score",
                "mood": mood, "start_seconds": round(cursor, 3),
                "duration_seconds": round(duration, 3),
                "end_seconds": round(cursor + duration, 3), "status": "unmatched",
            })

        shot_cursor = 0.0
        for shot in scene_shots:
            shot_duration = float(shot.get("duration_seconds", 0))
            if shot_duration <= 0:
                raise ValueError(f"shot {shot.get('shot_id')} has invalid duration")
            cue_rows = [(cue.get("kind"), cue.get("description", "")) for cue in shot.get("sound", [])
                        if cue.get("kind") in {"sound_effect", "ambience"}]
            combined = " ".join([str(shot.get("visual_action", "")), str(shot.get("purpose", ""))])
            inferred = _infer_effects(combined)
            for kind, description in inferred:
                if not any(existing_kind == kind and
                           set(_tokens(description)).intersection(_tokens(existing_desc))
                           for existing_kind, existing_desc in cue_rows):
                    cue_rows.append((kind, description))
            for index, (kind, description) in enumerate(cue_rows, 1):
                asset, score = _best_asset(kind, f"{description} {combined}", catalog)
                if not asset or score < minimum_match_score:
                    warnings.append(f"{shot.get('shot_id')}: no verified {kind} match for '{description}'")
                    events.append({
                        "event_id": f"{shot.get('shot_id')}-{kind}-{index}", "kind": kind,
                        "scene_id": scene_id, "shot_id": shot.get("shot_id"),
                        "description": description, "start_seconds": round(cursor + shot_cursor, 3),
                        "duration_seconds": round(shot_duration, 3),
                        "end_seconds": round(cursor + shot_cursor + shot_duration, 3),
                        "status": "unmatched",
                    })
                    continue
                events.append({
                    "event_id": f"{shot.get('shot_id')}-{kind}-{index}", "kind": kind,
                    "scene_id": scene_id, "shot_id": shot.get("shot_id"),
                    "asset_id": asset["asset_id"], "audio_file": asset["path"],
                    "description": description, "match_score": score,
                    "start_seconds": round(cursor + shot_cursor, 3),
                    "duration_seconds": round(shot_duration, 3),
                    "end_seconds": round(cursor + shot_cursor + shot_duration, 3),
                    "status": "matched", "license": asset.get("license_name", ""),
                    "attribution": asset.get("attribution", ""),
                })
            shot_cursor += shot_duration
        scene_rows.append({"scene_id": scene_id, "start_seconds": round(cursor, 3),
                           "duration_seconds": round(duration, 3), "mood": mood})
        cursor += duration

    events.sort(key=lambda e: (e["start_seconds"], e["kind"], e["event_id"]))
    matched = sum(e["status"] == "matched" for e in events)
    return {
        "schema_version": "1.0.0", "project_id": scenes[0].get("project_id") if scenes else None,
        "engine": "local_catalog_matcher", "execution_mode": "asset_selection",
        "duration_seconds": round(cursor, 3), "scene_timing": scene_rows,
        "matched_count": matched, "unmatched_count": len(events) - matched,
        "events": events, "warnings": warnings,
        "notes": [
            "This stage selects existing local audio files; it does not synthesize or download audio.",
            "Only assets marked license_status=verified are eligible for automatic selection.",
            "Review attribution and license terms before commercial distribution.",
            "Music is selected once per scene from the inferred mood; looping and crossfades are handled by the later mixer.",
        ],
    }

def main() -> None:
    parser = argparse.ArgumentParser(description="Automatically match local licensed audio to scenes and shots.")
    parser.add_argument("scenes", type=Path)
    parser.add_argument("shots", type=Path)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/sound_design_plan.json"))
    parser.add_argument("--minimum-match-score", type=float, default=0.08)
    parser.add_argument("--asset-root", type=Path, default=Path("."),
                        help="Root directory for verifying every selected licensed audio file.")
    args = parser.parse_args()
    plan = build_sound_design_plan(
        json.loads(args.scenes.read_text(encoding="utf-8")),
        json.loads(args.shots.read_text(encoding="utf-8")),
        json.loads(args.catalog.read_text(encoding="utf-8")),
        args.minimum_match_score,
        asset_root=args.asset_root,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Matched {plan['matched_count']} audio asset(s); {plan['unmatched_count']} cue(s) need review.")

if __name__ == "__main__":
    main()
