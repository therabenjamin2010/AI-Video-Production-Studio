# Procedural audio fallback

The studio can create draft WAV assets without downloading a generative model. This
fallback is deterministic procedural synthesis, **not AI inference**. It is intended
to keep storyboards and rough cuts moving while MOSS-SoundEffect or ACE-Step is
queued, unavailable, or not installed. The shell launcher now defaults to
`AUDIO_BACKEND=procedural` and `MUSIC_BACKEND=procedural`, so MOSS disk availability
cannot block a rough-cut audio pass. Opt into the real models explicitly with
`AUDIO_BACKEND=moss` and/or `MUSIC_BACKEND=acestep` only after their runtime and
weights have been verified.

## Generate missing sound effects, ambience, and a music bed

Prepare a sound-design plan JSON with unmatched events, then run:

```bash
python -m audio.generative build/sound_design_plan.json \
  --backend procedural \
  --music-backend procedural \
  --output-dir build/generated_audio \
  --output-plan build/generated_sound_design_plan.json \
  --seed 42
```

The renderer uses only Python's standard library. It writes real mono PCM WAV files
at 24 kHz and records `execution_mode: procedural_synthesis` and
`model_id: procedural-audio-v1` in the event metadata. It currently synthesizes
rain/water, wind/ambience, footsteps, door creaks, engines, impacts, whooshes,
fire crackle, and a simple tonal score. The result is a draft placeholder sound,
not a photorealistic recording or composed soundtrack.

When the real models are available, use `--backend moss` for effects and
`--music-backend acestep` for music. MOSS remains subject to the existing disk
headroom guard; do not bypass it. ACE-Step model initialization remains opt-in.

Listen to every generated file and review the mix before release. Check all
asset licences and voice/model terms before commercial use.

## Use it from a project package

The project-level audio package supports the same fallback, so the generated clips
are written into the project's generated-audio folder and the scene-synchronized
audio timeline is refreshed:

```python
from production.audio_package import prepare_audio_package, generate_audio_package

prepared = prepare_audio_package(
    root=".",
    project_id="my-film",
    catalog_file="audio/audio_catalog.json",
)
result = generate_audio_package(
    root=".",
    project_id="my-film",
    sound_design_plan_file=prepared["sound_design_plan_file"],
    backend_name="procedural",
    music_backend_name="procedural",
    seed=42,
)
print(result["status"], result["generation"]["generated_count"])
```

The project package path is the recommended route when building a film: it
rebuilds the audio timeline from the production package and includes both
ambience/effects and music events. This route is covered by an integration test
that verifies generated WAV files and their timeline entries.
