"""Human-approved, one-shot audio and edit-timeline corrections."""
from __future__ import annotations
import argparse, json
from pathlib import Path
from typing import Any


def _safe_path(root: Path, value: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute():
        raise ValueError("correction paths must be relative to the studio root")
    path = (root / candidate).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("correction path escapes studio root")
    return path


def apply_audio_operations(timeline: dict[str, Any], operations: list[dict[str, Any]]) -> dict[str, Any]:
    result = json.loads(json.dumps(timeline))
    events = {str(e.get("event_id")): e for e in result.get("events", [])}
    if not operations:
        raise ValueError("at least one approved audio operation is required")
    for op in operations:
        event_id = str(op.get("event_id", ""))
        if event_id not in events:
            raise ValueError(f"unknown audio event: {event_id}")
        event, kind = events[event_id], op.get("operation")
        if kind == "set_timing":
            start, duration = float(op["start_seconds"]), float(op["duration_seconds"])
            if start < 0 or not 0.05 <= duration <= 3600:
                raise ValueError("audio timing must have start >= 0 and duration between 0.05 and 3600 seconds")
            event.update(start_seconds=round(start, 3), duration_seconds=round(duration, 3),
                         end_seconds=round(start + duration, 3))
        elif kind == "set_gain":
            gain = float(op["gain_multiplier"])
            if not 0 <= gain <= 4:
                raise ValueError("gain_multiplier must be between 0 and 4")
            event["gain_multiplier"] = gain
        else:
            raise ValueError(f"unsupported audio correction operation: {kind}")
    result["correction_metadata"] = {"human_approved": True, "operations_applied": len(operations)}
    return result


def apply_edit_operations(shots_document: Any, operations: list[dict[str, Any]]) -> Any:
    wrapped = isinstance(shots_document, dict)
    result = json.loads(json.dumps(shots_document))
    shots = result.get("shots") if wrapped else result
    if not isinstance(shots, list) or not shots:
        raise ValueError("shots document must contain a non-empty shots list")
    by_id = {str(s.get("shot_id")): s for s in shots}
    if len(by_id) != len(shots) or "None" in by_id:
        raise ValueError("shot IDs must be present and unique")
    for op in operations:
        kind = op.get("operation")
        if kind == "set_shot_duration":
            shot_id = str(op.get("shot_id", ""))
            if shot_id not in by_id:
                raise ValueError(f"unknown shot: {shot_id}")
            duration = float(op["duration_seconds"])
            if not 0.1 <= duration <= 3600:
                raise ValueError("shot duration must be between 0.1 and 3600 seconds")
            by_id[shot_id]["duration_seconds"] = round(duration, 3)
        elif kind == "set_shot_order":
            order = op.get("shot_ids")
            if not isinstance(order, list) or len(order) != len(by_id) or set(order) != set(by_id):
                raise ValueError("shot_ids must list every shot exactly once")
            shots[:] = [by_id[sid] for sid in order]
        else:
            raise ValueError(f"unsupported edit correction operation: {kind}")
    if not operations:
        raise ValueError("at least one approved edit operation is required")
    if wrapped:
        result["correction_metadata"] = {"human_approved": True, "operations_applied": len(operations)}
    return result


def execute_approved_correction(root: Path, approval_file: str, ffmpeg: str = "ffmpeg") -> dict[str, Any]:
    root = root.resolve()
    approval_path = _safe_path(root, approval_file)
    approval = json.loads(approval_path.read_text(encoding="utf-8"))
    if approval.get("approved") is not True or not approval.get("reviewer"):
        raise ValueError("a named human approval is required")
    if approval.get("execution_status") not in {"approved_not_executed", None}:
        raise ValueError("approval has already been consumed or attempted")
    action, operations = approval.get("action"), approval.get("operations", [])
    approval["execution_status"] = "consumed_execution_attempt"
    approval_path.write_text(json.dumps(approval, indent=2) + "\n", encoding="utf-8")
    try:
        if action == "audio_correction":
            from audio.mixer import render_timeline
            source = _safe_path(root, approval["timeline_file"])
            timeline = apply_audio_operations(json.loads(source.read_text(encoding="utf-8")), operations)
            corrected = _safe_path(root, approval["corrected_timeline_file"])
            corrected.parent.mkdir(parents=True, exist_ok=True)
            corrected.write_text(json.dumps(timeline, indent=2) + "\n", encoding="utf-8")
            output = _safe_path(root, approval["output_file"])
            result = render_timeline(timeline, output, ffmpeg=ffmpeg, strict_assets=True)
        elif action == "editing_timeline_correction":
            from production.assembly import render_film
            shots_path = _safe_path(root, approval["shots_file"])
            manifest_path = _safe_path(root, approval["video_manifest_file"])
            shots = apply_edit_operations(json.loads(shots_path.read_text(encoding="utf-8")), operations)
            corrected = _safe_path(root, approval["corrected_shots_file"])
            corrected.parent.mkdir(parents=True, exist_ok=True)
            corrected.write_text(json.dumps(shots, indent=2) + "\n", encoding="utf-8")
            output = _safe_path(root, approval["output_file"])
            audio_file = approval.get("audio_file")
            subtitles_file = approval.get("subtitles_file")
            for optional in (audio_file, subtitles_file):
                if optional:
                    _safe_path(root, optional)
            result = render_film(shots, json.loads(manifest_path.read_text(encoding="utf-8")),
                output, audio_file=str(_safe_path(root, audio_file)) if audio_file else None,
                subtitles_file=str(_safe_path(root, subtitles_file)) if subtitles_file else None, ffmpeg=ffmpeg)
        else:
            raise ValueError("action must be audio_correction or editing_timeline_correction")
        approval.update(execution_status="rendered", result=result)
        approval_path.write_text(json.dumps(approval, indent=2) + "\n", encoding="utf-8")
        return result
    except Exception as exc:
        approval.update(execution_status="failed_consumed_no_replay", error=str(exc))
        approval_path.write_text(json.dumps(approval, indent=2) + "\n", encoding="utf-8")
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Execute a named, human-approved audio/edit correction once.")
    parser.add_argument("approval_file")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    result = execute_approved_correction(args.root, args.approval_file, args.ffmpeg)
    print(json.dumps({"status": result.get("status"), "output_file": result.get("output_file")}, indent=2))


if __name__ == "__main__":
    main()
