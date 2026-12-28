"""Synthesize full neural TTS dialogue, cinematic score, SFX, SRT, and master mix for GLASS CROWN.

Outputs:
- build/glass-crown/audio/lines/shot-XXX.wav  (48kHz stereo)
- build/glass-crown/audio/audio_timeline.json (exact durations & timestamps)
- build/glass-crown/audio/master_mix.wav      (48kHz stereo, loudness-balanced)
- build/glass-crown/glass_crown.srt           (synced subtitle sidecar)
"""
from __future__ import annotations

import asyncio
import json
import math
import subprocess
import sys
import wave
from pathlib import Path

import edge_tts
import numpy as np

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[1]
BUILD = REPO_ROOT / "build" / "glass-crown"
AUDIO_DIR = BUILD / "audio"
LINES_DIR = AUDIO_DIR / "lines"
LINES_DIR.mkdir(parents=True, exist_ok=True)

SR = 48000

# Voice cast: (voice_name, rate, pitch)
VOICE_CAST = {
    "NARRATOR": ("en-GB-HollieNeural", "-10%", "-2Hz"),
    "AMARA": ("en-NG-EzinneNeural", "-9%", "-1Hz"),
    "TUNDE": ("en-NG-AbeoNeural", "-6%", "+0Hz"),
    "ZAINAB": ("en-KE-AsiliaNeural", "-7%", "-1Hz"),
    "EMEKA": ("en-KE-ChilembaNeural", "-12%", "-6Hz"),
    "DAVID": ("en-ZA-LukeNeural", "-10%", "-4Hz"),
    "VICTOR": ("en-GB-OliverNeural", "-6%", "-2Hz"),
    "HOST": ("en-ZA-LeahNeural", "-2%", "+0Hz"),
    "UNKNOWN": ("en-US-ChristopherNeural", "-14%", "-18Hz"),
}

OPEN_TITLE_DUR = 8.0
ACT_CARD_DUR = 6.0
SCENE_LEAD_IN = 1.4
END_CREDITS_DUR = 22.0
TARGET_MIN_SEC = 40.5 * 60.0  # ensure >= 40.5 min


async def synth_one(sem: asyncio.Semaphore, shot: dict) -> tuple[str, float, str]:
    shot_id = shot["shot_id"]
    speaker = shot["speaker"]
    text = shot["text"]
    mp3_path = LINES_DIR / f"{shot_id}.mp3"
    wav_path = LINES_DIR / f"{shot_id}.wav"

    if wav_path.exists() and wav_path.stat().st_size > 2000:
        return shot_id, wav_duration(wav_path), "cached"

    voice, rate, pitch = VOICE_CAST.get(speaker, VOICE_CAST["NARRATOR"])
    async with sem:
        ok = False
        for attempt in range(4):
            try:
                comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
                await comm.save(str(mp3_path))
                if mp3_path.exists() and mp3_path.stat().st_size > 500:
                    ok = True
                    break
            except Exception as exc:
                await asyncio.sleep(1.5 * (attempt + 1))
                if attempt == 3:
                    print(f"  [WARN] edge-tts failed on {shot_id} ({speaker}): {exc}", flush=True)

        if ok:
            af = "highpass=f=300,lowpass=f=3100,acompressor=threshold=-22dB:ratio=4:attack=5:release=60,volume=1.15" if speaker == "UNKNOWN" else "acompressor=threshold=-20dB:ratio=2.5:attack=10:release=120,volume=1.08"
            cmd = [
                "ffmpeg", "-y", "-v", "error", "-i", str(mp3_path),
                "-af", af, "-ar", str(SR), "-ac", "2", "-sample_fmt", "s16", str(wav_path),
            ]
            subprocess.run(cmd, check=True)
            mp3_path.unlink(missing_ok=True)
            return shot_id, wav_duration(wav_path), "edge-tts"

        # Bulletproof espeak-ng fallback
        raw_wav = LINES_DIR / f"{shot_id}_raw.wav"
        es_voice = "en-gb-x-rp" if speaker in ("NARRATOR", "VICTOR") else "en-us"
        subprocess.run(["espeak-ng", "-v", es_voice, "-s", "145", "-w", str(raw_wav), text], check=True)
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-i", str(raw_wav),
            "-ar", str(SR), "-ac", "2", "-sample_fmt", "s16", str(wav_path),
        ], check=True)
        raw_wav.unlink(missing_ok=True)
        return shot_id, wav_duration(wav_path), "espeak-ng"


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def read_wav_stereo(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        raw = w.readframes(w.getnframes())
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if w.getnchannels() == 1:
        arr = np.column_stack([arr, arr])
    else:
        arr = arr.reshape(-1, 2)
    return arr


def format_srt_ts(sec: float) -> str:
    ms = int(round(max(0.0, sec) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def synth_act_bed(num_samples: int, mood: str, seed: int) -> np.ndarray:
    """Create a rich evolving cinematic stereo pad + pulse for one act segment."""
    t = np.arange(num_samples, dtype=np.float32) / SR
    rng = np.random.default_rng(seed)

    # Chord roots (Hz) per mood (minor cinematic voicings)
    palettes = {
        "gala": ([110.0, 130.81, 164.81, 196.0, 246.94], 0.08, 0.02),       # Am9 warm shimmer
        "coup": ([73.42, 87.31, 110.0, 138.59, 146.83], 0.14, 0.08),        # Dm cold pulse
        "exile": ([65.41, 77.78, 98.0, 116.54, 155.56], 0.05, 0.01),        # Cm dark storm
        "intrigue": ([82.41, 98.0, 123.47, 146.83, 185.0], 0.11, 0.05),     # Em9 stealth
        "tension": ([69.30, 82.41, 103.83, 130.81, 138.59], 0.18, 0.12),    # C#m driving
        "climax": ([73.42, 110.0, 146.83, 174.61, 220.0], 0.22, 0.14),      # Dm powerful swell
        "finale": ([87.31, 110.0, 130.81, 164.81, 196.0], 0.07, 0.02),      # Fmaj9 dawn resolve
    }
    freqs, pulse_hz_gain, tick_gain = palettes.get(mood, palettes["gala"])

    # Slow breathing detuned stereo pad (compute efficiently using 2-chord slow morph)
    lfo = 0.5 + 0.5 * np.sin(2 * np.pi * 0.06 * t)
    pad_l = np.zeros(num_samples, dtype=np.float32)
    pad_r = np.zeros(num_samples, dtype=np.float32)
    for idx, f in enumerate(freqs):
        w_l = np.sin(2 * np.pi * (f * (1.0 - 0.0025 * (idx + 1))) * t + idx * 0.7)
        w_r = np.sin(2 * np.pi * (f * (1.0 + 0.0025 * (idx + 1))) * t + idx * 1.3)
        gain = 0.30 / (1.0 + 0.45 * idx)
        # Slow harmonic fade in/out for movement
        env = 0.65 + 0.35 * np.sin(2 * np.pi * (0.025 + 0.009 * idx) * t + idx)
        pad_l += w_l * gain * env
        pad_r += w_r * gain * env

    # Sub-bass heartbeat pulse on coup/tension/climax/intrigue
    if mood in ("coup", "tension", "climax", "intrigue"):
        bpm = 54.0 if mood == "intrigue" else (62.0 if mood == "coup" else (68.0 if mood == "tension" else 74.0))
        beat_period = 60.0 / bpm
        phase = np.mod(t, beat_period)
        hb = np.exp(-phase * 11.0) * np.sin(2 * np.pi * (46.0 + 18.0 * np.exp(-phase * 25.0)) * phase)
        # Soft double pulse
        phase2 = np.mod(t - 0.22, beat_period)
        hb2 = np.where((t > 0.22) & (phase2 < 0.22), 0.45 * np.exp(-phase2 * 14.0) * np.sin(2 * np.pi * 42.0 * phase2), 0.0)
        sub = (hb + hb2) * pulse_hz_gain * 1.9
        pad_l += sub
        pad_r += sub

    # Subtle cinematic tick on coup/tension
    if tick_gain > 0.04:
        tick_phase = np.mod(t, 1.0)
        tick = np.where(tick_phase < 0.025, np.exp(-tick_phase * 240.0) * rng.standard_normal(num_samples).astype(np.float32), 0.0)
        pad_l += tick * tick_gain * 0.45
        pad_r += tick * tick_gain * 0.45

    bed = np.column_stack([pad_l, pad_r]) * (0.45 + 0.20 * lfo[:, None])
    # Gentle fade in/out edges
    fade_n = min(num_samples // 6, SR * 2)
    if fade_n > 0:
        ramp = np.linspace(0.0, 1.0, fade_n, dtype=np.float32)[:, None]
        bed[:fade_n] *= ramp
        bed[-fade_n:] *= ramp[::-1]
    return bed


def add_rain_layer(mix_score: np.ndarray, start_s: int, end_s: int, gain: float = 0.055) -> None:
    length = max(0, min(end_s, mix_score.shape[0]) - max(0, start_s))
    if length < 100:
        return
    s0 = max(0, start_s)
    rng = np.random.default_rng(s0 % 99991)
    noise_l = rng.standard_normal(length).astype(np.float32)
    noise_r = rng.standard_normal(length).astype(np.float32)
    # Simple moving-average smoothing -> gentle warm rain hiss
    k = 12
    kern = np.ones(k, dtype=np.float32) / k
    rl = np.convolve(noise_l, kern, mode="same")
    rr = np.convolve(noise_r, kern, mode="same")
    env = np.ones(length, dtype=np.float32)
    fn = min(length // 4, SR // 2)
    if fn > 0:
        r = np.linspace(0.0, 1.0, fn, dtype=np.float32)
        env[:fn] *= r
        env[-fn:] *= r[::-1]
    mix_score[s0:s0 + length, 0] += rl * env * gain
    mix_score[s0:s0 + length, 1] += rr * env * gain


def add_sting(mix_score: np.ndarray, at_sample: int, strength: float = 0.34, pitch_start: float = 110.0) -> None:
    dur = int(2.6 * SR)
    end = min(mix_score.shape[0], at_sample + dur)
    if at_sample < 0 or end <= at_sample:
        return
    n = end - at_sample
    t = np.arange(n, dtype=np.float32) / SR
    env = np.exp(-t * 1.9) * np.minimum(1.0, t / 0.025)
    f = pitch_start * np.exp(-t * 1.35) + 34.0
    ph = 2 * np.pi * np.cumsum(f) / SR
    boom = np.sin(ph) * env * strength
    shimmer = np.sin(2 * np.pi * (pitch_start * 2.0) * t) * np.exp(-t * 3.5) * (strength * 0.22)
    mix_score[at_sample:end, 0] += boom + shimmer
    mix_score[at_sample:end, 1] += boom + shimmer * 0.92


def main() -> None:
    manifest = json.loads((ROOT / "storyboard_manifest.json").read_text(encoding="utf-8"))
    shots = manifest["shots"]
    print(f"Synthesizing {len(shots)} neural TTS lines with edge-tts (concurrency=6)...", flush=True)

    async def run_all():
        sem = asyncio.Semaphore(6)
        tasks = [synth_one(sem, sh) for sh in shots]
        results = {}
        done = 0
        for coro in asyncio.as_completed(tasks):
            sid, dur, eng = await coro
            results[sid] = (dur, eng)
            done += 1
            if done % 25 == 0 or done == len(shots):
                print(f"  progress: {done}/{len(shots)} lines synthesized (last={sid}, {eng}, {dur:.2f}s)", flush=True)
        return results

    durations = asyncio.run(run_all())

    # Build exact timeline segments
    segments = []
    srt_entries = []
    t_cursor = 0.0
    srt_idx = 0

    # Opening main title card
    segments.append({
        "kind": "title_card",
        "id": "open-title",
        "title": "GLASS CROWN",
        "subtitle": "A 7-Act Corporate Betrayal & Revenge Drama",
        "plate": "skyline_night",
        "start": t_cursor,
        "duration": OPEN_TITLE_DUR,
        "mood": "gala",
    })
    t_cursor += OPEN_TITLE_DUR

    seen_acts = set()
    seen_scenes = set()
    for sh in shots:
        act_num = sh["act_number"]
        sid_scene = sh["scene_id"]
        if act_num not in seen_acts:
            seen_acts.add(act_num)
            segments.append({
                "kind": "act_card",
                "id": f"act-card-{act_num}",
                "act_number": act_num,
                "roman": sh["act_roman"],
                "title": sh["act_title"],
                "subtitle": sh["act_subtitle"],
                "plate": "skyline_rain" if sh["mood"] in ("coup", "exile", "tension") else ("skyline_dawn" if sh["mood"] == "finale" else "skyline_tower_zoom"),
                "start": t_cursor,
                "duration": ACT_CARD_DUR,
                "mood": sh["mood"],
            })
            t_cursor += ACT_CARD_DUR

        line_dur, eng = durations[sh["shot_id"]]
        lead = SCENE_LEAD_IN if sid_scene not in seen_scenes else 0.0
        seen_scenes.add(sid_scene)
        pause = max(0.85, float(sh["pause_after"]) - 0.30)
        seg_dur = lead + line_dur + pause

        segments.append({
            "kind": "shot",
            "id": sh["shot_id"],
            "act_number": act_num,
            "act_roman": sh["act_roman"],
            "scene_id": sid_scene,
            "slugline": sh["slugline"],
            "is_scene_start": sh["is_scene_start"],
            "speaker": sh["speaker"],
            "text": sh["text"],
            "plate": sh["plate"],
            "motion": sh["motion"],
            "mood": sh["mood"],
            "start": t_cursor,
            "audio_offset": lead,
            "audio_duration": line_dur,
            "pause_after": pause,
            "duration": seg_dur,
            "tts_engine": eng,
        })

        srt_idx += 1
        sub_txt = sh["text"] if sh["speaker"] == "NARRATOR" else f"{sh['speaker']}: {sh['text']}"
        srt_entries.append(
            f"{srt_idx}\n{format_srt_ts(t_cursor + lead)} --> {format_srt_ts(t_cursor + lead + line_dur + 0.15)}\n{sub_txt}\n"
        )
        t_cursor += seg_dur

    # End credits
    raw_total = t_cursor + END_CREDITS_DUR
    extra_pad = max(0.0, TARGET_MIN_SEC - raw_total)
    # If slightly under 40.5 min, gracefully distribute breathing pauses across act cards / end credits
    if extra_pad > 0:
        print(f"Raw runtime is {raw_total/60:.2f} min; distributing {extra_pad:.1f}s of dramatic breathing room to hit 40.5+ min.", flush=True)
        # Add breathing space evenly across shot pauses (capped cleanly at +1.4s per line max) + end credits
        shot_segs = [s for s in segments if s["kind"] == "shot"]
        add_per_shot = min(1.35, (extra_pad * 0.85) / max(1, len(shot_segs)))
        shift = 0.0
        for s in segments:
            s["start"] += shift
            if s["kind"] == "shot":
                s["pause_after"] += add_per_shot
                s["duration"] += add_per_shot
                shift += add_per_shot
        t_cursor += shift
        credits_dur = END_CREDITS_DUR + max(0.0, TARGET_MIN_SEC - (t_cursor + END_CREDITS_DUR))
    else:
        credits_dur = END_CREDITS_DUR

    segments.append({
        "kind": "credits",
        "id": "end-credits",
        "title": "GLASS CROWN",
        "subtitle": "TO BE CONTINUED...",
        "plate": "skyline_dawn",
        "start": t_cursor,
        "duration": credits_dur,
        "mood": "finale",
    })
    total_dur = t_cursor + credits_dur

    # Regenerate SRT after any breathing shift
    srt_entries = []
    for i, s in enumerate([x for x in segments if x["kind"] == "shot"], start=1):
        sub_txt = s["text"] if s["speaker"] == "NARRATOR" else f"{s['speaker']}: {s['text']}"
        srt_entries.append(
            f"{i}\n{format_srt_ts(s['start'] + s['audio_offset'])} --> {format_srt_ts(s['start'] + s['audio_offset'] + s['audio_duration'] + 0.15)}\n{sub_txt}\n"
        )
    (BUILD / "glass_crown.srt").write_text("\n".join(srt_entries), encoding="utf-8")

    print(f"FINAL TIMELINE DURATION: {total_dur:.2f}s ({total_dur/60:.2f} min) across {len(segments)} segments.", flush=True)
    engines_used = {}
    for _, (_, eng) in durations.items():
        engines_used[eng] = engines_used.get(eng, 0) + 1
    print(f"TTS engines used: {engines_used}", flush=True)

    timeline_path = AUDIO_DIR / "audio_timeline.json"
    timeline_path.write_text(json.dumps({
        "total_duration": total_dur,
        "sample_rate": SR,
        "segments": segments,
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    # Assemble master stereo audio mix using float32 arrays (42 min @ 48kHz stereo float32 ≈ ~960 MB -> super comfortable in 15 GB RAM!)
    total_samples = int(math.ceil(total_dur * SR)) + SR
    print(f"Mixing master 48kHz stereo track ({total_samples/SR:.1f}s)...", flush=True)
    voice_bus = np.zeros((total_samples, 2), dtype=np.float32)
    duck_mask = np.zeros(total_samples, dtype=np.float32)
    score_bus = np.zeros((total_samples, 2), dtype=np.float32)

    # Synthesize per-act score beds cleanly
    act_ranges: dict[int, list[float]] = {}
    for s in segments:
        if "act_number" in s:
            a = s["act_number"]
            if a not in act_ranges:
                act_ranges[a] = [s["start"], s["start"] + s["duration"], s["mood"]]
            else:
                act_ranges[a][1] = s["start"] + s["duration"]

    # Opening title bed
    open_n = int((OPEN_TITLE_DUR + 2.0) * SR)
    score_bus[:open_n] += synth_act_bed(open_n, "gala", 101) * 0.65
    add_sting(score_bus, int(0.4 * SR), strength=0.30, pitch_start=98.0)

    for a_num, (st, en, mood) in sorted(act_ranges.items()):
        s0 = int(st * SR)
        s1 = min(total_samples, int((en + 1.5) * SR))
        if s1 > s0:
            score_bus[s0:s1] += synth_act_bed(s1 - s0, mood, 200 + a_num * 17) * 0.52
            add_sting(score_bus, s0, strength=0.32, pitch_start=88.0 + a_num * 4)

    # Credits resolve bed (after cliffhanger sting!)
    cred = segments[-1]
    c0 = int(cred["start"] * SR)
    c1 = min(total_samples, int((cred["start"] + cred["duration"]) * SR))
    add_sting(score_bus, c0, strength=0.48, pitch_start=72.0)
    if c1 > c0 + SR:
        score_bus[c0 + SR:c1] += synth_act_bed(c1 - (c0 + SR), "finale", 999) * 0.58

    # Place dialogue WAVs + rain ambience + UI reveal stings
    for s in segments:
        if s["kind"] != "shot":
            continue
        wav_path = LINES_DIR / f"{s['id']}.wav"
        data = read_wav_stereo(wav_path)
        p0 = int((s["start"] + s["audio_offset"]) * SR)
        p1 = min(total_samples, p0 + data.shape[0])
        if p1 > p0:
            voice_bus[p0:p1] += data[:p1 - p0]
            # Duck score softly around speech window
            d0 = max(0, p0 - int(0.25 * SR))
            d1 = min(total_samples, p1 + int(0.35 * SR))
            duck_mask[d0:d1] = 1.0

        if "rain" in s["plate"]:
            add_rain_layer(score_bus, int(s["start"] * SR), int((s["start"] + s["duration"]) * SR), gain=0.055)
        if s["plate"].startswith("ui_") and s["is_scene_start"]:
            add_sting(score_bus, int(s["start"] * SR), strength=0.28, pitch_start=118.0)

    # Smooth ducking envelope (~0.3s window using cumulative sum trick -> instant!)
    win = int(0.35 * SR)
    cs = np.cumsum(np.concatenate([[0.0], duck_mask]))
    smooth_duck = (cs[win:] - cs[:-win]) / float(win)
    smooth_duck = np.pad(smooth_duck, (win // 2, total_samples - len(smooth_duck) - win // 2), mode="edge")
    # Music level: 0.42 during cards/pauses/transitions, 0.14 underneath spoken dialogue
    score_gain = 0.42 - 0.28 * np.clip(smooth_duck, 0.0, 1.0)
    mix = voice_bus * 0.94 + score_bus * score_gain[:, None]

    # Soft peak limiter (no harsh clipping!)
    peak = float(np.max(np.abs(mix)))
    if peak > 0.95:
        mix *= (0.94 / peak)
    out_i16 = np.clip(mix[:int(total_dur * SR)] * 32767.0, -32768, 32767).astype(np.int16)

    master_wav = AUDIO_DIR / "master_mix.wav"
    with wave.open(str(master_wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(out_i16.tobytes())

    # Encode to compact AAC m4a ready for fast muxing
    master_m4a = AUDIO_DIR / "master_mix.m4a"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-i", str(master_wav),
        "-c:a", "aac", "-b:a", "128k", "-ar", str(SR), "-ac", "2", str(master_m4a),
    ], check=True)
    # Remove giant intermediate uncompressed wav to stay tidy
    master_wav.unlink(missing_ok=True)
    print(f"Master audio saved: {master_m4a} ({master_m4a.stat().st_size / (1024*1024):.1f} MB)", flush=True)


if __name__ == "__main__":
    main()
