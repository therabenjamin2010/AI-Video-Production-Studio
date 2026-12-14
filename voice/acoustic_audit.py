"""Lightweight WAV-level voice continuity audit (not speaker identity verification).

This module compares measurable delivery properties between generated dialogue
clips assigned to the same character. It deliberately does not claim to identify
a speaker: RMS level, silence ratio, and zero-crossing rate are coarse screening
signals that can flag inconsistent recordings for human audition.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import wave
from pathlib import Path
from typing import Any


def _read_pcm16(path: Path) -> tuple[int, list[int]]:
    with wave.open(str(path), "rb") as wav:
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        rate = wav.getframerate()
        frames = wav.getnframes()
        if channels != 1 or width != 2 or rate <= 0 or frames <= 0:
            raise ValueError(f"{path}: expected non-empty mono 16-bit PCM WAV")
        raw = wav.readframes(frames)
    import struct
    samples = list(struct.unpack("<" + "h" * (len(raw) // 2), raw))
    if not samples:
        raise ValueError(f"{path}: WAV contains no samples")
    return rate, samples


def measure_voice_clip(path: str | Path) -> dict[str, float | str | int]:
    """Measure duration, RMS level, silence fraction and zero-crossing rate."""
    source = Path(path)
    rate, samples = _read_pcm16(source)
    normalized = [sample / 32768.0 for sample in samples]
    rms = math.sqrt(sum(value * value for value in normalized) / len(normalized))
    dbfs = 20 * math.log10(max(rms, 1e-9))
    silence_threshold = 10 ** (-45 / 20)
    silence_ratio = sum(abs(value) < silence_threshold for value in normalized) / len(normalized)
    crossings = sum(
        1 for left, right in zip(normalized, normalized[1:])
        if (left < 0 <= right) or (right < 0 <= left)
    )
    zcr = crossings / max(1, len(normalized) - 1)
    return {
        "file": source.name,
        "sample_rate": rate,
        "duration_seconds": round(len(samples) / rate, 4),
        "rms_dbfs": round(dbfs, 2),
        "silence_ratio": round(silence_ratio, 4),
        "zero_crossing_rate": round(zcr, 5),
    }


def audit_character_voice(clips: list[dict[str, Any]], *,
                          max_level_spread_db: float = 8.0,
                          max_silence_spread: float = 0.25,
                          max_zcr_relative_spread: float = 0.65) -> dict[str, Any]:
    """Flag delivery outliers within a character's clips; require human audition."""
    if not isinstance(clips, list) or not clips:
        raise ValueError("clips must be a non-empty list")
    measured = []
    for clip in clips:
        if not isinstance(clip, dict) or not clip.get("path"):
            raise ValueError("each clip needs a path")
        measured.append({
            "character_id": str(clip.get("character_id", "")),
            **measure_voice_clip(clip["path"]),
        })
    character_ids = {item["character_id"] for item in measured}
    if len(character_ids) != 1 or "" in character_ids:
        raise ValueError("all clips must belong to the same non-empty character_id")

    levels = [float(item["rms_dbfs"]) for item in measured]
    silences = [float(item["silence_ratio"]) for item in measured]
    zcrs = [float(item["zero_crossing_rate"]) for item in measured]
    level_spread = max(levels) - min(levels)
    silence_spread = max(silences) - min(silences)
    zcr_median = statistics.median(zcrs)
    zcr_spread = (max(zcrs) - min(zcrs)) / max(zcr_median, 1e-5)
    flags = []
    if level_spread > max_level_spread_db:
        flags.append("large_recording_level_variation")
    if silence_spread > max_silence_spread:
        flags.append("large_silence_ratio_variation")
    if zcr_spread > max_zcr_relative_spread:
        flags.append("large_spectral_texture_proxy_variation")

    return {
        "schema_version": "1.0.0",
        "character_id": next(iter(character_ids)),
        "clip_count": len(measured),
        "measurements": measured,
        "variation": {
            "rms_level_spread_db": round(level_spread, 2),
            "silence_ratio_spread": round(silence_spread, 4),
            "zero_crossing_relative_spread": round(zcr_spread, 4),
        },
        "flags": flags,
        "status": "review_required" if flags else "screening_passed",
        "speaker_identity_verified": False,
        "human_audition_required": True,
        "limitation": (
            "These signal-level metrics are not speaker embeddings and cannot prove "
            "that clips sound like the same person. Audition the clips before approval."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Screen same-character WAV clips for delivery variation.")
    parser.add_argument("manifest", type=Path, help="JSON list of {character_id, path} items")
    parser.add_argument("--output", type=Path, default=Path("build/voice_acoustic_audit.json"))
    args = parser.parse_args()
    result = audit_character_voice(json.loads(args.manifest.read_text(encoding="utf-8")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{result['status']}: {result['clip_count']} clip(s); human audition required.")


if __name__ == "__main__":
    main()
