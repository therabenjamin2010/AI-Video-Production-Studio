"""Render a synchronized audio timeline with FFmpeg, music looping and dialogue ducking."""
from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path
from typing import Any

DEFAULT_GAINS = {"dialogue": 1.0, "music": 0.24, "ambience": 0.32, "sound_effect": 0.82}
GROUPS = ("dialogue", "music", "effects")


def build_ffmpeg_command(
    timeline: dict[str, Any],
    output: str,
    ffmpeg: str = "ffmpeg",
    gains: dict[str, float] | None = None,
    duck_music: bool = True,
) -> tuple[list[str], list[str]]:
    """Build a shell-free FFmpeg command and return skipped-event warnings."""
    levels = {**DEFAULT_GAINS, **(gains or {})}
    for kind, value in levels.items():
        if not isinstance(value, (int, float)) or not 0 <= value <= 4:
            raise ValueError(f"gain for {kind} must be between 0 and 4")
    inputs, filters, grouped = [], [], {name: [] for name in GROUPS}
    warnings = []
    timeline_duration = 0.0
    events = [e for e in timeline.get("events", []) if e.get("audio_file") and e.get("status") != "unmatched"]
    for event in events:
        path = Path(event["audio_file"])
        if not path.is_file():
            warnings.append(f"{event.get('event_id')}: audio file not found: {path}")
            continue
        kind = event.get("kind")
        if kind not in {"dialogue", "music", "ambience", "sound_effect"}:
            warnings.append(f"{event.get('event_id')}: unsupported audio kind '{kind}'")
            continue
        try:
            duration = float(event.get("duration_seconds", 0))
            start = float(event.get("start_seconds", 0))
        except (TypeError, ValueError):
            raise ValueError(f"{event.get('event_id')}: invalid timing") from None
        if not math.isfinite(duration) or not math.isfinite(start) or duration <= 0 or start < 0:
            raise ValueError(f"{event.get('event_id')}: invalid timing")
        timeline_duration = max(timeline_duration, start + duration)
        # FFmpeg input indexes count each -i option, not every CLI token.
        # Music/ambience add -stream_loop and -1 before -i, so len(inputs)
        # would skip indexes and produce invalid filtergraph references.
        index = sum(1 for token in inputs if token == "-i")
        if kind in {"music", "ambience"}:
            inputs.extend(["-stream_loop", "-1", "-i", str(path)])
        else:
            inputs.extend(["-i", str(path)])
        label = f"ev{index}"
        delay = round(start * 1000)
        try:
            event_gain = float(event.get("gain_multiplier", 1.0))
        except (TypeError, ValueError):
            raise ValueError(f"{event.get('event_id')}: gain_multiplier must be between 0 and 4") from None
        if not math.isfinite(event_gain) or not 0 <= event_gain <= 4:
            raise ValueError(f"{event.get('event_id')}: gain_multiplier must be between 0 and 4")
        gain = levels[kind] * event_gain
        try:
            fade_in = float(event.get("fade_in_seconds", 0))
            fade_out = float(event.get("fade_out_seconds", 0))
        except (TypeError, ValueError):
            raise ValueError(f"{event.get('event_id')}: fade durations must be finite and non-negative") from None
        if (not math.isfinite(fade_in) or not math.isfinite(fade_out)
                or fade_in < 0 or fade_out < 0 or fade_in + fade_out > duration):
            raise ValueError(
                f"{event.get('event_id')}: fade durations must be finite, non-negative, "
                "and their sum cannot exceed the event duration"
            )
        chain = [
            f"[{index}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo",
            f"atrim=duration={duration:.3f},asetpts=PTS-STARTPTS",
        ]
        if fade_in > 0:
            chain.append(f"afade=t=in:st=0:d={fade_in:.3f}")
        if fade_out > 0:
            chain.append(f"afade=t=out:st={duration - fade_out:.3f}:d={fade_out:.3f}")
        chain.extend([f"volume={gain:.4f}", f"adelay={delay}|{delay}[{label}]"])
        filters.append(",".join(chain))
        group = "effects" if kind in {"ambience", "sound_effect"} else kind
        grouped[group].append(f"[{label}]")

    if not any(grouped.values()):
        raise ValueError("no usable audio files found in the timeline")
    mix_labels = {}
    for group, labels in grouped.items():
        if not labels:
            continue
        out_label = f"{group}bus"
        if len(labels) == 1:
            filters.append(f"{labels[0]}anull[{out_label}]")
        else:
            filters.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0[{out_label}]")
        mix_labels[group] = out_label

    if duck_music and "music" in mix_labels and "dialogue" in mix_labels:
        filters.append(
            f"[{mix_labels['music']}][{mix_labels['dialogue']}]"
            "sidechaincompress=threshold=0.025:ratio=8:attack=15:release=320[musicduck]"
        )
        mix_labels["music"] = "musicduck"

    buses = [f"[{mix_labels[name]}]" for name in GROUPS if name in mix_labels]
    filters.append(
        f"{''.join(buses)}amix=inputs={len(buses)}:duration=longest:normalize=0,"
        "alimiter=limit=0.95,loudnorm=I=-16:TP=-1.5:LRA=11[out]"
    )
    command = [ffmpeg, "-y", *inputs, "-filter_complex", ";".join(filters),
               "-map", "[out]"]
    if str(output).lower().endswith(".wav"):
        command.extend(["-c:a", "pcm_s16le"])
    else:
        command.extend(["-c:a", "libmp3lame", "-b:a", "192k"])
    # loudnorm may negotiate a 192 kHz filter output; pin delivery audio to
    # the Studio's 48 kHz timeline standard.
    command.extend(["-ar", "48000"])
    # Looped music/ambience inputs are infinite by design; cap the output to
    # the final timeline event so FFmpeg cannot render silence/music forever.
    command.extend(["-t", f"{timeline_duration:.3f}"])
    command.append(str(output))
    return command, warnings


def render_timeline(timeline: dict[str, Any], output: Path, ffmpeg: str = "ffmpeg",
                    gains: dict[str, float] | None = None, duck_music: bool = True,
                    strict_assets: bool = False) -> dict[str, Any]:
    command, warnings = build_ffmpeg_command(timeline, str(output), ffmpeg, gains, duck_music)
    if strict_assets and warnings:
        raise FileNotFoundError("; ".join(warnings))
    output.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({result.returncode}): {result.stderr[-2000:]}")
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError(f"FFmpeg returned success but did not create a non-empty audio mix: {output}")
    return {"status": "rendered", "output_file": str(output), "size_bytes": output.stat().st_size, "warnings": warnings,
            "command": command, "mixing": {"music_ducking": duck_music, "target_loudness_lufs": -16}}


def main() -> None:
    parser = argparse.ArgumentParser(description="Mix dialogue, music, ambience and effects from an audio timeline.")
    parser.add_argument("timeline", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/final_audio.wav"))
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--no-ducking", action="store_true")
    parser.add_argument("--strict-assets", action="store_true")
    args = parser.parse_args()
    timeline = json.loads(args.timeline.read_text(encoding="utf-8"))
    result = render_timeline(timeline, args.output, args.ffmpeg,
                             duck_music=not args.no_ducking, strict_assets=args.strict_assets)
    print(f"Rendered audio mix: {result['output_file']}")
    for warning in result["warnings"]:
        print(f"WARNING: {warning}")


if __name__ == "__main__":
    main()
