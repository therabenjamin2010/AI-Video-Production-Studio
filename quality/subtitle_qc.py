"""Structural subtitle validation for SRT delivery files."""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path
from typing import Any

TIMESTAMP = re.compile(r"^(\d{2,}):(\d{2}):(\d{2}),(\d{3})$")


def _milliseconds(value: str) -> int | None:
    match = TIMESTAMP.match(value.strip())
    if not match:
        return None
    hours, minutes, seconds, millis = map(int, match.groups())
    if minutes > 59 or seconds > 59:
        return None
    return ((hours * 3600 + minutes * 60 + seconds) * 1000) + millis


def inspect_srt(path: str | Path, encoding: str = "utf-8-sig") -> dict[str, Any]:
    source = Path(path)
    if not source.is_file():
        return {"status": "failed", "path": str(source), "cue_count": 0,
                "issues": [{"code": "subtitle_file_missing", "severity": "error"}]}
    try:
        raw = source.read_text(encoding=encoding)
    except (OSError, UnicodeError) as exc:
        return {"status": "failed", "path": str(source), "cue_count": 0,
                "issues": [{"code": "subtitle_file_unreadable", "severity": "error",
                            "message": type(exc).__name__}]}
    issues = []
    blocks = [block for block in re.split(r"\r?\n\s*\r?\n", raw.strip()) if block.strip()]
    valid_cues = 0
    previous_start = -1
    for index, block in enumerate(blocks, 1):
        lines = [line.strip("\ufeff").strip() for line in block.splitlines()]
        if len(lines) < 3:
            code = "subtitle_text_empty" if len(lines) == 2 and "-->" in lines[1] else "subtitle_cue_incomplete"
            issues.append({"code": code, "severity": "error", "cue": index})
            continue
        timing = lines[1]
        if "-->" not in timing:
            issues.append({"code": "subtitle_timing_missing", "severity": "error", "cue": index})
            continue
        left_part, right_part = timing.split("-->", 1)
        left_tokens, right_tokens = left_part.strip().split(), right_part.strip().split()
        if not left_tokens or not right_tokens:
            issues.append({"code": "subtitle_timestamp_invalid", "severity": "error", "cue": index})
            continue
        start, end = _milliseconds(left_tokens[0]), _milliseconds(right_tokens[0])
        if start is None or end is None:
            issues.append({"code": "subtitle_timestamp_invalid", "severity": "error", "cue": index})
            continue
        if end <= start:
            issues.append({"code": "subtitle_end_not_after_start", "severity": "error", "cue": index})
            continue
        if start < previous_start:
            issues.append({"code": "subtitle_cues_out_of_order", "severity": "warning", "cue": index})
        if not any(line.strip() for line in lines[2:]):
            issues.append({"code": "subtitle_text_empty", "severity": "error", "cue": index})
            continue
        previous_start = start
        valid_cues += 1
    if not blocks:
        issues.append({"code": "subtitle_file_empty", "severity": "error"})
    status = "failed" if any(item["severity"] == "error" for item in issues) else ("review" if issues else "inspected")
    return {"status": status, "path": str(source), "cue_count": valid_cues,
            "issues": issues,
            "limitations": ["Structural SRT checks only; no speech-to-text comparison, translation review, reading-speed assessment or synchronization against dialogue audio."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate SRT subtitle structure.")
    parser.add_argument("subtitle_file", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/subtitle_qc_report.json"))
    args = parser.parse_args()
    report = inspect_srt(args.subtitle_file)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Subtitle QC: {report['cue_count']} valid cues; status={report['status']}.")
    if report["status"] == "failed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
