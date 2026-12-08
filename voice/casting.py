"""Deterministic character-to-voice matching against a local TTS voice catalog."""
from __future__ import annotations
import re
import argparse
import json
from pathlib import Path
from typing import Any

_MATCH_FIELDS = ("accent", "age_quality", "pitch", "timbre", "delivery_style")

def _tokens(value: Any) -> set[str]:
    if not isinstance(value, str):
        return set()
    return set(re.findall(r"[a-z0-9]+", value.lower()))

def _similarity(preference: Any, candidate: Any) -> float:
    wanted, available = _tokens(preference), _tokens(candidate)
    if not wanted:
        return 0.0
    if not available:
        return 0.0
    return len(wanted & available) / len(wanted | available)

def _language_matches(wanted: str, available: str) -> bool:
    a, b = wanted.lower().replace("_", "-"), available.lower().replace("_", "-")
    return a == b or a.split("-")[0] == b.split("-")[0]

def score_voice_match(brief: dict[str, Any], candidate: dict[str, Any]) -> float | None:
    """Return a 0..100 metadata match score; incompatible languages return None."""
    language = brief.get("language", "en")
    if not _language_matches(language, candidate.get("language", "")):
        return None
    weights = {"accent": 2, "age_quality": 1, "pitch": 2, "timbre": 2, "delivery_style": 2}
    earned = total = 0.0
    for field, weight in weights.items():
        preference = brief.get(field)
        if not preference or str(preference).lower() == "unspecified":
            continue
        total += weight
        earned += weight * _similarity(preference, candidate.get(field, ""))
    return round(100 * earned / total, 2) if total else 50.0

def match_character_voices(voice_briefs: list[dict[str, Any]],
                           voice_catalog: list[dict[str, Any]]) -> dict[str, Any]:
    """Assign distinct catalog voices to characters, highest score first.

    The result is an audition recommendation, never an automatically approved voice.
    """
    if not isinstance(voice_briefs, list) or not isinstance(voice_catalog, list):
        raise ValueError("voice_briefs and voice_catalog must be lists")
    seen_characters: set[str] = set()
    seen_voice_ids: set[str] = set()
    for candidate in voice_catalog:
        voice_id = candidate.get("voice_id")
        if not isinstance(voice_id, str) or not voice_id.strip():
            raise ValueError("every catalog voice needs a non-empty voice_id")
        if voice_id in seen_voice_ids:
            raise ValueError(f"duplicate catalog voice_id: {voice_id}")
        seen_voice_ids.add(voice_id)
    assignments = []
    used_voice_ids: set[str] = set()
    ordered_briefs = sorted(voice_briefs, key=lambda item: item.get("character_id", ""))
    for brief in ordered_briefs:
        character_id = brief.get("character_id")
        if not isinstance(character_id, str) or not character_id.strip():
            raise ValueError("every voice brief needs a character_id")
        if character_id in seen_characters:
            raise ValueError(f"duplicate character voice brief: {character_id}")
        seen_characters.add(character_id)
        ranked = []
        for index, candidate in enumerate(voice_catalog):
            voice_id = candidate["voice_id"]
            if voice_id in used_voice_ids:
                continue
            score = score_voice_match(brief, candidate)
            if score is not None:
                ranked.append((score, -index, candidate))
        if not ranked:
            raise ValueError(f"no distinct compatible voice remains for character {character_id}")
        score, _, candidate = max(ranked, key=lambda item: (item[0], item[1]))
        used_voice_ids.add(candidate["voice_id"])
        profile = dict(brief)
        for key in ("provider", "model_name", "model_version", "voice_id", "language",
                    "accent", "age_quality", "pitch", "timbre", "delivery_style"):
            if candidate.get(key) not in (None, ""):
                profile[key] = candidate[key]
        profile["voice_mode"] = "built_in_synthetic_voice"
        profile["status"] = "auditioning"
        profile["notes"] = (str(profile.get("notes", "")) +
            f" Candidate {candidate['voice_id']} ranked {score:.2f}/100 by metadata; audition and director approval required.").strip()
        assignments.append({"character_id": character_id, "voice_profile": profile,
                            "match_score": score, "candidate_voice_id": candidate["voice_id"]})
    return {"schema_version": "1.0.0", "assignment_count": len(assignments),
            "unique_voice_count": len(used_voice_ids), "assignments": assignments,
            "status": "audition_recommendations",
            "warning": "Metadata ranking is a shortlist aid, not an audio audition or proof of perceived voice quality."}

def normalize_voice_catalog(data: Any) -> list[dict[str, Any]]:
    """Accept either the legacy list or the downloader-generated catalog object."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("voices"), list):
        return data["voices"]
    if isinstance(data, dict) and isinstance(data.get("models"), list):
        return data["models"]
    raise ValueError("voice catalog must be a list or contain a voices/models list")


def main() -> None:
    parser = argparse.ArgumentParser(description="Match screenplay character voice briefs to a local TTS voice catalog.")
    parser.add_argument("voice_briefs", type=Path)
    parser.add_argument("voice_catalog", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/voice_cast.json"))
    args = parser.parse_args()
    briefs = json.loads(args.voice_briefs.read_text(encoding="utf-8"))
    catalog_data = json.loads(args.voice_catalog.read_text(encoding="utf-8"))
    catalog = normalize_voice_catalog(catalog_data)
    result = match_character_voices(briefs, catalog)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Recommended {result['assignment_count']} distinct character voice(s). Listen to auditions and approve before synthesis.")

if __name__ == "__main__":
    main()
