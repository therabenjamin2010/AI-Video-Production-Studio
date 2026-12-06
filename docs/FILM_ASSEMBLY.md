# Automated film assembly

The production assembly stage joins one successfully generated clip per storyboard shot, normalizes each clip to a common canvas and frame rate, optionally adds the final audio mix and an SRT subtitle track, and renders an H.264/AAC MP4 master with FFmpeg.

## Prerequisites

- FFmpeg installed and available on PATH (or pass `--ffmpeg`).
- A completed `shots.json` storyboard and `video_manifest.json` from `generation.video_runner`.
- Every shot must have a matching request and a result with status `succeeded`. Mock/simulated results are deliberately rejected.
- Generated clip paths or URLs must be readable by the FFmpeg process. ComfyUI URLs are not automatically downloaded or copied into the project asset library.

## Render the dialogue/music/SFX mix

Create the synchronized audio timeline and render it using the existing audio stages:

```bash
python -m audio.timeline build/storyboard/scenes.json build/storyboard/shots.json \\
  build/dialogue_audio_manifest.json --sound-design-plan build/generated_sound_design_plan.json \\
  --output build/audio_timeline.json
python -m audio.mixer build/audio_timeline.json --output build/final_audio.wav
```

## Create subtitles and assemble the film

```bash
python -m production.assembly build/storyboard/shots.json build/video_manifest.json \\
  --audio build/final_audio.wav --timeline build/audio_timeline.json \\
  --output build/final_film.mp4
```

The timeline option creates an SRT file next to the output and muxes it as a selectable MP4 subtitle track. To use an existing SRT, pass `--subtitles captions.srt` instead. Audio and subtitles are optional.

## What the renderer does

- Preserves storyboard shot order and planned shot durations.
- Scales each clip to fit the target canvas, pads to the requested aspect ratio, sets square pixels, normalizes FPS and pixel format, then concatenates the clips.
- Adds the already-rendered audio mix as AAC and pads its tail if it is shorter than the film; output is capped to the sum of shot durations.
- Adds SRT captions as a selectable `mov_text` subtitle stream.
- Fails before FFmpeg runs if any storyboard shot has a missing, failed or simulated video result.

## Current limitations

This is a first-cut assembly renderer, not a full nonlinear editor. It uses straight cuts, not AI-selected transitions; it does not yet do shot-level retiming, optical-flow interpolation, color matching, audio/video lip-sync correction, title cards, credits, or automatic scene-level pacing. Dialogue subtitles use the timeline's planned dialogue start/end times; when dialogue duration was estimated rather than measured, subtitle timing is approximate. For best results, generate and approve all clips and dialogue WAVs first, then rebuild the timeline using measured audio durations. Real rendering has not been verified in GitHub Actions because CI does not download model outputs or require FFmpeg media assets.
