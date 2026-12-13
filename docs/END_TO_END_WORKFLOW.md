# End-to-End Production Workflow

This guide connects the implemented modules into a practical local production sequence. It is an operator-run workflow, not a one-click hosted service. Keep every approved input, model checkpoint, generation manifest and QC report under the project build directory.

## 0. Local prerequisites

- Python 3.10+ and this repository.
- FFmpeg and FFprobe on PATH for video/audio processing.
- A running ComfyUI instance with compatible image/video workflows and locally installed checkpoints.
- Piper and a compatible local voice model for dialogue synthesis.
- MOSS-SoundEffect and ACE-Step only if using the optional generative audio adapters. The standard-library procedural audio backend can create playable draft WAVs without downloading model weights.
- Optional OpenCV, Pillow, PyTorch/OpenCLIP and model checkpoints for advanced visual analysis.

No model weights are bundled. Review each model, checkpoint, custom node, dataset and audio asset license before commercial use. Hardware requirements depend on model size and resolution; an Android phone is not a practical substitute for a GPU workstation or hosted compute for most diffusion/video models.

## 1. Parse screenplay and build the creative plan

```bash
python -m storyboard.pipeline screenplay.fountain \
  --project-id film-001 --script-id script-v1 \
  --title "Film Title" --output-dir build/storyboard \
  --visual-style balanced_hybrid
```

Review scenes, characters, environments, voice briefs, visual reference prompts, shot durations, style choices and `continuity_report.json`. Correct incomplete character/environment bibles and approve reference designs before generation. The director layer is currently deterministic rule-based planning, not an LLM screenplay director.

## 2. Approve character voice casting and synthesize dialogue

Create a local voice catalog and approve auditioned character assignments:

```bash
python -m voice.casting build/storyboard/voice_briefs.json voice_catalog.json \
  --output build/voice_cast.json
```

After every principal character has a distinct approved voice profile and stable voice ID:

```bash
python -m voice.synthesis build/storyboard/scenes.json build/voice_cast.json \
  --backend piper --piper-executable piper \
  --output-dir build/dialogue_audio \
  --manifest build/dialogue_audio_manifest.json
```

Piper synthesis requires locally installed, licensed voice models. The current pipeline preserves voice IDs across scenes; expressive emotion controls, pronunciation QA, diarization and lip-sync remain separate capabilities requiring further adapters.

## 3. Generate visual references and shot images

Use the visual-reference plan and image runner. The offline mock runner validates job wiring only; it does not create images. For real still-image generation, run ComfyUI with an explicitly selected checkpoint and compatible workflow. Keep approved character/environment reference images and consistency profiles in the project assets directory. Use the reference-conditioning options only when the ComfyUI workflow supports the required nodes.

Review every generated reference sheet before using it as a locked identity baseline. Generate shot stills and maintain asset IDs and manifests.

## 4. Generate shot video

Prepare shot-level video generation jobs and submit them to a configured ComfyUI workflow for the chosen local video model. The workflow must expose the input nodes and reference-conditioning nodes expected by the adapter. Check generated clip files and manifests; a mock or simulated result cannot be assembled as a real film.

## 5. Run visual and motion quality checks

Recommended review order:

1. Technical still-image QC: `quality.visual_qc`.
2. Optional image similarity against approved references: `quality.semantic_consistency`.
3. Sampled-frame similarity against character/environment references: `quality.video_understanding`.
4. Temporal motion diagnostics: `quality.temporal_consistency`.
5. Geometric character tracking: `quality.character_tracking`.
6. Optional local face-reference matching: `quality.face_identity`.
7. Human review and controlled regeneration queue: `quality.review`.

The face identity stage requires a local YuNet ONNX detector plus a separately implemented face-embedding adapter and approved reference portraits. The tests use fake adapters; no real identity model weights are included. Embedding similarity and tracking are not guarantees of identity or continuity.

## 6. Build synchronized audio and sound design

Create a sound design plan from the screenplay, shots and a verified local audio catalog:

```bash
python -m audio.sound_design build/storyboard/scenes.json \
  build/storyboard/shots.json examples/audio-asset-catalog.json \
  --output build/sound_design_plan.json
```

Build the timeline from dialogue and shot plans:

```bash
python -m audio.timeline build/storyboard/scenes.json \
  build/storyboard/shots.json build/dialogue_audio_manifest.json \
  --sound-design-plan build/sound_design_plan.json \
  --output build/audio_timeline.json
```

Generate missing SFX/music using one of three routes: (a) `procedural` for playable deterministic WAV drafts without model weights, (b) MOSS-SoundEffect and ACE-Step for actual generative-model inference when their weights and compatible hardware are available, or (c) `mock` for wiring tests only. Procedural audio is synthesized by project code; it is not AI inference. Mix the approved audio files:

```bash
python -m audio.mixer build/audio_timeline.json --output build/final_audio.wav
```

Run audio QC with an asset manifest based on `examples/audio-qc-manifest.template.json`. Listen to the complete mix; technical level checks cannot judge speech intelligibility, emotional performance, voice identity or music suitability.

## 7. Assemble film master and subtitles

Create SRT from the timeline and assemble only after every shot has a real, successful video asset:

```bash
python -m production.assembly build/storyboard/shots.json \
  build/video_manifest.json --audio build/final_audio.wav \
  --timeline build/audio_timeline.json \
  --output build/final_film.mp4
```

The current assembler performs normalized straight-cut concatenation. It does not yet provide an NLE-grade timeline, transitions, optical-flow retiming, automatic color matching, shot-aware pacing or lip-sync correction.

## 8. Export delivery aspect ratios

```bash
python -m production.exports build/final_film.mp4 \
  --output-dir build/exports --fit pad
```

This creates landscape, vertical and square derivatives. Center-crop is available, but all crops and title/subtitle safe areas must be reviewed manually.

## 9. Verify and package delivery

Create an input manifest using `examples/delivery-manifest.template.json`, listing the final masters, exports, subtitles, artwork and other assets with their declared provenance/license metadata:

```bash
python -m production.delivery examples/delivery-manifest.template.json \
  --base-dir . --output build/delivery_manifest.json
```

A clean manifest checks file presence and hashes only. It does not independently clear copyright or grant permission to publish. Human release approval and platform upload remain external steps.

## 10. What is and is not complete

Implemented and covered by repository tests: screenplay planning, schemas/bibles, style selection, deterministic director planning, local adapter contracts, voice casting/synthesis adapter, audio timeline/mixing, local sound-generation adapters, shot video request/ComfyUI adapter, film assembly, QC/reporting, face-matching adapter contract, multi-format export and delivery manifest.

Still dependent on operator-supplied local software/models and actual inference: full-resolution image/video generation, Piper speech synthesis, MOSS/ACE-Step generative SFX/music, OpenCLIP similarity, face embeddings and YuNet weights. The new GitHub Actions CPU Piper workflow independently generated and uploaded two real WAV dialogue samples, bypassing Kaggle output retrieval for TTS. The integration smoke now uses `en_US-kristin-medium`, listed by Piper's current commercial-use guide as public-domain training data and trained from scratch. Preserve its MODEL_CARD and verify the downloaded revision. The Piper runtime is GPL-3.0-or-later, which must be handled if bundled/distributed. A Wan 2.1 T4 smoke run reported generating a short MP4, but its output has not yet been recovered because Kaggle output retrieval has returned HTTP 429. CI validates Python logic and the media assembly path; the passing two-shot smoke export used procedural audio and test visuals, not a complete AI-generated film.

Further product-level work remains: integrated graphical production UI, intelligent shot reframing, native timeline editor, advanced transitions, robust lip-sync, expressive TTS control, automated speech/pronunciation checks, model installation/compute management, and optional publishing connectors.
