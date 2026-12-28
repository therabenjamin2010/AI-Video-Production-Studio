# GLASS CROWN

**A 7-Act Corporate Betrayal & Revenge Feature Microdrama (16:9, ~42 minutes)**  
Produced inside **AI-Video-Production-Studio**.

## Story Overview

When Amara Okafor's husband (**Tunde Balogun**) and best friend (**Zainab Bello**) slip a forged power-of-attorney amendment into her fifth-anniversary closing binder, they vote her out of her own Victoria Island fintech empire and lock her out in the rain. What they overlook is the dormant maritime trust her late father hid behind an encrypted drive—**Crownhold Meridian Limited**. Six weeks later, at the televised Investor Summit, Amara triggers the debt-to-equity foreclosure live onstage and takes back everything—only to receive one final encrypted call from Zurich questioning how her father really died.

## Structure (7 Acts • 25 Scenes • 186 Shots)

1. **ACT I — THE GOLDEN TOAST** (`scene-001` to `scene-004`)
2. **ACT II — THE HOSTILE TAKEOVER** (`scene-005` to `scene-008`)
3. **ACT III — THE FALL & THE SHADOW** (`scene-009` to `scene-011`)
4. **ACT IV — THE SILENT ALLY** (`scene-012` to `scene-013b`)
5. **ACT V — CRACKS IN THE THRONE** (`scene-014` to `scene-016`)
6. **ACT VI — THE RECKONING** (`scene-017` to `scene-019`)
7. **ACT VII — GLASS CROWN** (`scene-020` to `scene-022`, plus cliffhanger)

## Voice Cast (`edge-tts` Neural Voices)

| Character | Role | Voice |
|---|---|---|
| Amara Okafor | Protagonist (Founder & CEO) | `en-NG-EzinneNeural` |
| Tunde Balogun | Antagonist (COO / Husband) | `en-NG-AbeoNeural` |
| Zainab Bello | Antagonist (VP Strategy / Best Friend) | `en-KE-AsiliaNeural` |
| Barrister Emeka Nwosu | Senior Counsel (SAN) | `en-KE-ChilembaNeural` |
| David Mensah | Senior Debt Financier | `en-ZA-LukeNeural` |
| Victor Adeyemi | Rival Private Equity Acquirer | `en-GB-OliverNeural` |
| Host | Gala MC / Financial Anchor | `en-ZA-LeahNeural` |
| Narrator | Storyteller | `en-GB-HollieNeural` |
| Unknown Caller | Cliffhanger Voice (bandpass filtered) | `en-US-ChristopherNeural` |

## Project Files & Studio Schema Records

- `project.json` — Validated Studio project contract
- `integrated-project.json` — Integrated pipeline descriptor
- `characters/*.json` — 6 approved character records
- `locations/*.json` — 6 approved Lagos location records
- `scripts/script-v1.json` & `scripts/glass-crown.fountain` — Full 7-act screenplay
- `scenes/*.json` — 25 schema-validated scenes
- `shots/*.json` — 186 schema-validated shots
- `assets/stills/` — Generated photorealistic 16:9 reference stills + hand-free prop crop
- `assets/plates/` — 22 color-graded 1280×720 cinematic plates & bespoke UI evidence plates
- `storyboard_manifest.json` — Shot-to-plate timeline manifest

## Deliverables (`build/glass-crown/`)

- `glass_crown_full_film.mp4` — Final 1280×720, 24fps H.264/AAC playable MP4 animatic (~42 min)
- `glass_crown.srt` — Synced SRT subtitle sidecar
- `audio/master_mix.m4a` — Mixed neural dialogue + procedural score + rain/sting SFX
- `qc/report.json` — Non-destructive FFmpeg/FFprobe technical QC report

## Reproduction Pipeline

```bash
python3 projects/glass-crown/build_plates.py
python3 projects/glass-crown/generate_studio_project.py
python3 projects/glass-crown/synth_audio.py
python3 projects/glass-crown/render_film.py
python3 scripts/video_quality_report.py build/glass-crown/glass_crown_full_film.mp4 --output build/glass-crown/qc/report.json
```

> **Production Note:** The rendered MP4 is a **feature-length cinematic animatic** (AI-generated photorealistic stills + color-graded/composed 16:9 plates + smooth Ken Burns camera motion + neural TTS dialogue + burned-in captions + procedural score & SFX). It does **not** use GPU text-to-video diffusion for moving characters. The validated Studio JSON files and Fountain screenplay are structured so individual shots can later be fed into your ComfyUI/Kaggle Wan 2.1 or SVD XT GPU workflows.
