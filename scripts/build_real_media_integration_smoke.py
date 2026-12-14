"""Build a real-media integration smoke: Wan AI footage + Piper dialogue + procedural audio.

This is intentionally a short one-shot integration test, not a finished multi-shot film.
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from audio.generative import ProceduralAudioGenerator
from voice.synthesis import build_dialogue_requests, run_synthesis
OUT = ROOT / "build" / "real-media-integration-smoke"
MODEL = ROOT / "models" / "piper" / "en_US-kristin-medium.onnx"
MODEL_CARD = MODEL.with_name(MODEL.stem + ".MODEL_CARD")
VIDEO = ROOT / "build" / "real-media-integration-smoke" / "wan21_t4_smoke.mp4"


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True)


def concatenate_voice(results: list[dict], output: Path) -> float:
    audio_paths = [Path(x["audio_file"]) for x in results]
    if not audio_paths or any(not p.is_file() for p in audio_paths):
        raise RuntimeError("Piper did not create every requested dialogue WAV.")
    rate = 22050
    silence_frames = int(rate * 0.25)
    with wave.open(str(output), "wb") as dst:
        dst.setnchannels(1)
        dst.setsampwidth(2)
        dst.setframerate(rate)
        for index, path in enumerate(audio_paths):
            with wave.open(str(path), "rb") as src:
                if src.getnchannels() != 1 or src.getsampwidth() != 2 or src.getframerate() != rate:
                    raise RuntimeError(f"Unexpected Piper WAV format: {path}")
                dst.writeframes(src.readframes(src.getnframes()))
            if index < len(audio_paths) - 1:
                dst.writeframes(b"\x00\x00" * silence_frames)
    with wave.open(str(output), "rb") as wav:
        return wav.getnframes() / wav.getframerate()


def probe(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_name,width,height,sample_rate,channels",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(result.stdout)
    if not data.get("streams") or float(data.get("format", {}).get("duration", 0)) <= 0:
        raise RuntimeError(f"FFprobe did not validate {path}")
    return data


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    if not MODEL.is_file():
        raise FileNotFoundError(f"Piper voice model missing: {MODEL}")
    card_text = MODEL_CARD.read_text(encoding="utf-8")
    if "License: public domain" not in card_text or "Trained from scratch" not in card_text:
        raise RuntimeError("The exact Piper voice MODEL_CARD is not the expected public-domain/trained-from-scratch version.")
    voice_card_copy = OUT / "en_US-kristin-medium.MODEL_CARD"
    shutil.copy2(MODEL_CARD, voice_card_copy)
    voice_card_sha256 = hashlib.sha256(MODEL_CARD.read_bytes()).hexdigest()
    if not VIDEO.is_file() or VIDEO.stat().st_size < 10000:
        raise FileNotFoundError(f"Recovered Wan MP4 missing or too small: {VIDEO}")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("FFmpeg and FFprobe are required.")

    scenes = [
        {"scene_id": "scene-001", "dialogue_blocks": [
            {"character_id": "narrator", "text": "A new journey begins in a city shaped by dust and silence."}
        ]},
        {"scene_id": "scene-002", "dialogue_blocks": [
            {"character_id": "narrator", "text": "Even here, the next chapter is waiting to be written."}
        ]},
    ]
    cast = {"assignments": [{
        "character_id": "narrator",
        "voice_profile": {
            "voice_profile_id": "integration-narrator",
            "project_id": "real-media-integration-smoke",
            "voice_id": "en_US-kristin-medium",
            "provider": "piper",
            "model_name": str(MODEL.resolve()),
            "language": "en-US",
            "speaking_rate": 1.0,
            "status": "approved",
        },
    }]}
    voice_dir = OUT / "voice"
    requests = build_dialogue_requests(scenes, cast, str(voice_dir))
    synthesis = run_synthesis(
        requests, backend="piper",
        executable=str(Path(__import__("os").environ["PIPER_VENV"]) / "bin" / "piper"),
    )
    if synthesis.get("generated_count") != 2 or synthesis.get("simulated_count") != 0:
        raise RuntimeError("Expected two real Piper-generated dialogue files.")
    if len({x.get("voice_id") for x in synthesis["results"]}) != 1:
        raise RuntimeError("Narrator voice ID changed across scenes.")

    dialogue = OUT / "dialogue.wav"
    dialogue_duration = concatenate_voice(synthesis["results"], dialogue)
    audio = ProceduralAudioGenerator(sample_rate=24000)
    ambience = OUT / "ambience_procedural.wav"
    music = OUT / "music_procedural.wav"
    sfx = OUT / "sfx_procedural.wav"
    audio.generate("Low cinematic wind ambience with distant city atmosphere", dialogue_duration, ambience, seed=41)
    audio.generate("Subtle cinematic instrumental underscore, restrained and hopeful", dialogue_duration, music, seed=42)
    audio.generate("A single close wooden door creak followed by a soft latch click", 1.2, sfx, seed=43)

    mixed = OUT / "real_media_integration_landscape.mp4"
    run([
        "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(VIDEO),
        "-i", str(dialogue), "-i", str(ambience), "-i", str(music), "-i", str(sfx),
        "-filter_complex",
        "[1:a]volume=1.0[d];[2:a]aresample=48000,volume=0.18[a];"
        "[3:a]aresample=48000,volume=0.10[m];"
        "[4:a]aresample=48000,volume=0.22,adelay=1200|1200[s];"
        "[d][a][m][s]amix=inputs=4:duration=first:dropout_transition=0[mix]",
        "-map", "0:v:0", "-map", "[mix]", "-t", f"{dialogue_duration:.3f}",
        "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2",
        "-r", "16", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart",
        str(mixed),
    ])

    exports = {"landscape_16_9": mixed}
    for name, size in (("portrait_9_16", "720:1280"), ("square_1_1", "1080:1080")):
        target = OUT / f"real_media_integration_{name}.mp4"
        run([
            "ffmpeg", "-y", "-i", str(mixed),
            "-vf", f"scale={size}:force_original_aspect_ratio=decrease,pad={size}:(ow-iw)/2:(oh-ih)/2",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", str(target),
        ])
        exports[name] = target

    validations = {name: probe(path) for name, path in exports.items()}
    report = {
        "status": "INTEGRATION_SMOKE_PASSED",
        "classification": "real_ai_video_plus_real_tts_plus_procedural_audio",
        "video_generation": {
            "model": "Wan 2.1 T2V 1.3B FP16",
            "source_file": VIDEO.name,
            "source_bytes": VIDEO.stat().st_size,
            "source_clip_reused_to_cover_narration": True,
            "source_clip_is_ai_generated": True,
        },
        "narration": {
            "backend": "Piper",
            "voice_id": "en_US-kristin-medium",
            "generated_count": synthesis["generated_count"],
            "simulated_count": synthesis["simulated_count"],
            "same_character_voice_across_scenes": True,
            "voice_model_license": "public_domain",
            "model_card_sha256": voice_card_sha256,
            "piper_runtime_license": "GPL-3.0-or-later",
            "duration_seconds": round(dialogue_duration, 3),
        },
        "sound": {
            "sfx_ambience_backend": "project-original procedural synthesis",
            "music_backend": "project-original procedural synthesis",
            "sfx_generated": True,
            "sfx_file": sfx.name,
            "ambience_file": ambience.name,
            "music_file": music.name,
            "model_generated": False,
        },
        "exports": {name: {"file": path.name, "bytes": path.stat().st_size,
                           "probe": validations[name]} for name, path in exports.items()},
        "limitations": [
            "This is a short one-shot integration smoke, not a finished multi-shot film.",
            "The same AI-generated Wan clip is looped to cover the two-scene narration.",
            "Procedural SFX, ambience and music are deterministic project-original synthesis, not MOSS or ACE-Step model outputs.",
            "The Piper voice license must be reviewed before commercial distribution.",
            "Character visual consistency across independently generated shots has not yet been validated.",
        ],
    }
    (OUT / "integration_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (OUT / "README.txt").write_text(
        "Real-media integration smoke\n\n"
        "Contains one real Wan 2.1-generated video clip, two real Piper-generated narration lines "
        "for the same character across two scenes, project-original procedural SFX, ambience "
        "and music, and FFmpeg landscape/portrait/square exports. The video shot is looped to cover the "
        "narration; this is not a finished multi-shot film.\n",
        encoding="utf-8",
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
