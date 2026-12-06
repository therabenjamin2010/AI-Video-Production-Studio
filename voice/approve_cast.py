"""Apply explicit human decisions to character voice-casting recommendations."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any


def approve_voice_cast(recommendations: dict[str, Any], approvals: dict[str, Any]) -> dict[str, Any]:
    decisions = approvals.get("approvals")
    if not isinstance(decisions, list):
        raise ValueError("approval file must contain an approvals list")
    by_character = {}
    for item in decisions:
        if not isinstance(item, dict) or not item.get("character_id"):
            raise ValueError("each approval needs a character_id")
        character_id = str(item["character_id"])
        if character_id in by_character:
            raise ValueError(f"duplicate approval for {character_id}")
        by_character[character_id] = item
    assignments = []
    for original in recommendations.get("assignments", []):
        item = dict(original)
        character_id = item.get("character_id")
        decision = by_character.get(character_id)
        if decision is None:
            raise ValueError(f"missing explicit voice decision for {character_id}")
        selected_id = decision.get("voice_id", item.get("candidate_voice_id"))
        if selected_id != item.get("candidate_voice_id"):
            raise ValueError(f"{character_id}: selected voice_id does not match ranked candidate; rerun casting with a corrected catalog")
        approved = decision.get("approved") is True
        profile = dict(item.get("voice_profile", {}))
        profile["status"] = "approved" if approved else "rejected"
        profile["approval_note"] = str(decision.get("note", ""))
        item["voice_profile"] = profile
        item["approval_status"] = profile["status"]
        assignments.append(item)
    extra = set(by_character) - {x.get("character_id") for x in recommendations.get("assignments", [])}
    if extra:
        raise ValueError(f"approval file contains unknown characters: {sorted(extra)}")
    return {"schema_version": "1.0.0", "assignment_count": len(assignments),
            "approved_count": sum(x["approval_status"] == "approved" for x in assignments),
            "rejected_count": sum(x["approval_status"] == "rejected" for x in assignments),
            "assignments": assignments, "status": "approved" if assignments and all(
                x["approval_status"] == "approved" for x in assignments) else "review_required",
            "human_approval_record": approvals,
            "notes": ["Voice recommendations are metadata matches; human audition and explicit approval are required.",
                      "Only approved profiles can pass the voice synthesis stage."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply explicit human voice audition decisions.")
    parser.add_argument("recommendations", type=Path)
    parser.add_argument("approvals", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/approved_voice_cast.json"))
    args = parser.parse_args()
    result = approve_voice_cast(json.loads(args.recommendations.read_text(encoding="utf-8")),
                                json.loads(args.approvals.read_text(encoding="utf-8")))
    if result["status"] != "approved":
        raise SystemExit("Not every character voice is approved; review and update the approval file.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Approved {result['approved_count']} distinct character voice(s).")


if __name__ == "__main__":
    main()
