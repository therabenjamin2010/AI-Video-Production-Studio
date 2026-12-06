"""Parse a practical subset of Fountain/plain-text screenplays into scene records.

Supported conventions:
- Scene headings beginning INT., EXT., INT./EXT., INT/EXT., I/E, or EST.
- Uppercase character cues followed by dialogue or a parenthetical.
- Parentheticals immediately below a character cue.
- Action, dialogue, and common transitions (CUT TO:, FADE OUT.).

This is a lightweight deterministic parser, not a full Fountain specification
implementation. Unrecognized formatting is preserved as action text where possible.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


SCENE_HEADING = re.compile(
    r"^(?:INT\.?|EXT\.?|INT\.?\s*/\s*EXT\.?|EXT\.?\s*/\s*INT\.?|I/E\.?|EST\.?)\s+.+$",
    re.IGNORECASE,
)
TRANSITION = re.compile(
    r"^(?:CUT TO:|MATCH CUT TO:|SMASH CUT TO:|FADE IN:|FADE OUT\.?|DISSOLVE TO:|END)$",
    re.IGNORECASE,
)
PARENTHETICAL = re.compile(r"^\(.+\)$")


def slugify(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return value or "item"


def _is_character_cue(line: str, next_line: str | None) -> bool:
    candidate = line.strip()
    if not candidate or len(candidate) > 45 or next_line is None:
        return False
    if SCENE_HEADING.match(candidate) or TRANSITION.match(candidate):
        return False
    if PARENTHETICAL.match(candidate):
        return False
    # Character cues are conventionally uppercase and followed by dialogue.
    letters = [c for c in candidate if c.isalpha()]
    if not letters or candidate != candidate.upper():
        return False
    if not re.fullmatch(r"[A-Z0-9 ._()'-]+", candidate):
        return False
    following = next_line.strip()
    return bool(following) and (PARENTHETICAL.match(following) or not SCENE_HEADING.match(following))


def _heading_parts(heading: str) -> tuple[str, str, str]:
    normalized = re.sub(r"\s+", " ", heading.strip())
    prefix = re.match(r"^(INT\.?\s*/\s*EXT\.?|EXT\.?\s*/\s*INT\.?|INT\.?|EXT\.?|I/E\.?|EST\.?)\s*", normalized, re.I)
    int_ext = "unspecified"
    location_time = normalized
    if prefix:
        marker = prefix.group(1).upper().replace(".", "").replace(" ", "")
        int_ext = "INT_EXT" if "/" in marker or marker == "I/E" else ("INT" if marker == "INT" else "EXT")
        location_time = normalized[prefix.end():]
    pieces = re.split(r"\s+-\s+", location_time, maxsplit=1)
    location = pieces[0].strip(" .-") or "unspecified location"
    time_text = pieces[1].lower() if len(pieces) > 1 else ""
    if "DAWN" in time_text:
        time_of_day = "dawn"
    elif "DAY" in time_text or "AFTERNOON" in time_text:
        time_of_day = "day"
    elif "DUSK" in time_text or "SUNSET" in time_text or "EVENING" in time_text:
        time_of_day = "dusk"
    elif "NIGHT" in time_text or "LATER THAT NIGHT" in time_text:
        time_of_day = "night"
    else:
        time_of_day = "unspecified"
    return location, int_ext, time_of_day


def parse_screenplay(
    text: str,
    project_id: str,
    script_id: str,
    title: str,
    created_at: str = "2026-01-01T00:00:00Z",
    default_scene_seconds: float = 30.0,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return a script record and ordered scene records from screenplay text."""
    if not text.strip():
        raise ValueError("Screenplay text is empty")
    if default_scene_seconds <= 0:
        raise ValueError("default_scene_seconds must be greater than zero")

    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    scenes: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    dialogue_character: str | None = None
    dialogue_parenthetical: str | None = None
    dialogue_blocks: list[dict[str, str]] = []
    action_lines: list[str] = []
    all_characters: set[str] = set()

    def flush_dialogue() -> None:
        nonlocal dialogue_character, dialogue_parenthetical
        dialogue_character = None
        dialogue_parenthetical = None

    def flush_scene() -> None:
        nonlocal current, action_lines, dialogue_blocks
        if current is None:
            return
        action = " ".join(part.strip() for part in action_lines if part.strip()).strip()
        dialogue_text = " ".join(block["text"] for block in dialogue_blocks)
        summary_source = action or dialogue_text or current["slugline"]
        summary = re.split(r"(?<=[.!?])\s+", summary_source)[0][:500]
        current["action"] = action
        current["summary"] = summary
        current["dialogue_blocks"] = dialogue_blocks
        current["character_ids"] = sorted({b["character_id"] for b in dialogue_blocks})
        current["estimated_duration_seconds"] = max(
            10.0, round((len((action + " " + dialogue_text).split()) / 2.5), 1)
        ) if action or dialogue_text else default_scene_seconds
        current["shot_ids"] = []
        current["status"] = "drafted"
        scenes.append(current)
        current = None
        action_lines = []
        dialogue_blocks = []
        flush_dialogue()

    for index, raw in enumerate(lines):
        line = raw.strip()
        next_line = lines[index + 1] if index + 1 < len(lines) else None
        if not line:
            flush_dialogue()
            continue
        if line.startswith("#") or line.startswith("Title:") or line.startswith("Author:"):
            continue
        if SCENE_HEADING.match(line):
            flush_scene()
            location, int_ext, time_of_day = _heading_parts(line)
            current = {
                "schema_version": "1.0.0",
                "scene_id": f"scene-{len(scenes) + 1:03d}",
                "project_id": project_id,
                "script_id": script_id,
                "scene_number": len(scenes) + 1,
                "slugline": line,
                "summary": "",
                "location_id": slugify(location),
                "time_of_day": time_of_day,
                "interior_exterior": int_ext,
                "character_ids": [],
                "action": "",
                "dialogue_blocks": [],
                "estimated_duration_seconds": default_scene_seconds,
                "continuity_notes": [],
                "shot_ids": [],
                "status": "outlined",
            }
            action_lines = []
            dialogue_blocks = []
            flush_dialogue()
            continue
        if current is None:
            # Ignore title-page material before the first scene heading.
            continue
        if TRANSITION.match(line):
            action_lines.append(line)
            flush_dialogue()
            continue
        if _is_character_cue(line, next_line):
            flush_dialogue()
            dialogue_character = slugify(re.sub(r"\s*\([^)]*\)", "", line).strip())
            all_characters.add(dialogue_character)
            dialogue_parenthetical = None
            continue
        if dialogue_character:
            if PARENTHETICAL.match(line):
                dialogue_parenthetical = line.strip("() ")
                continue
            dialogue_blocks.append({
                "character_id": dialogue_character,
                "text": line,
                **({"parenthetical": dialogue_parenthetical} if dialogue_parenthetical else {}),
            })
            dialogue_parenthetical = None
        else:
            action_lines.append(line)

    flush_scene()
    if not scenes:
        raise ValueError("No screenplay scene headings found. Use headings such as INT. ROOM - NIGHT.")

    script = {
        "schema_version": "1.0.0",
        "script_id": script_id,
        "project_id": project_id,
        "title": title,
        "version_number": 1,
        "status": "draft",
        "created_at": created_at,
        "format": "screenplay",
        "scene_ids": [scene["scene_id"] for scene in scenes],
        "content_markdown": text,
        "revision_notes": "Parsed by the lightweight screenplay parser; review scene and dialogue extraction.",
    }
    return script, scenes


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse a Fountain/plain-text screenplay into script and scene JSON.")
    parser.add_argument("screenplay", type=Path)
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--script-id", default="screenplay-v1")
    parser.add_argument("--title", default=None)
    parser.add_argument("--output-dir", type=Path, default=Path("build/screenplay"))
    parser.add_argument("--default-scene-seconds", type=float, default=30.0)
    args = parser.parse_args()

    source = args.screenplay.read_text(encoding="utf-8")
    title = args.title or args.screenplay.stem.replace("-", " ").replace("_", " ").title()
    script, scenes = parse_screenplay(
        source, args.project_id, args.script_id, title,
        default_scene_seconds=args.default_scene_seconds,
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "script.json").write_text(json.dumps(script, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (args.output_dir / "scenes.json").write_text(json.dumps(scenes, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Parsed {len(scenes)} scenes into {args.output_dir}")


if __name__ == "__main__":
    main()
