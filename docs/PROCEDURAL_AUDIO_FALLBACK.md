# Procedural audio fallback

The studio can create draft WAV assets without downloading a generative model. This
fallback is deterministic procedural synthesis, **not AI inference**. It is intended
to keep storyboards and rough cuts moving while MOSS-SoundEffect or ACE-Step is
queued, unavailable, or not installed.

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
