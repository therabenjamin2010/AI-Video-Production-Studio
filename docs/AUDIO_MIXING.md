# Automatic audio mixing and rendering

The `audio.mixer` module turns a completed audio timeline into a single WAV or MP3 using a locally installed FFmpeg binary.

## Run

```bash
python -m audio.mixer build/audio_timeline.json \
  --output build/final_audio.wav
```

The mixer:
- places each audio file at its timeline start time
- trims effects and dialogue to their planned duration
- supports optional per-event `fade_in_seconds` and `fade_out_seconds` to avoid abrupt starts and cutoffs; fade values are validated against the event duration
- loops background music to cover its scene event
- applies default relative levels (dialogue 1.0, music 0.24, ambience 0.32, effects 0.82)
- automatically ducks the music under dialogue with side-chain compression
- applies a limiter and EBU-style loudness normalization target of -16 LUFS

Use `--no-ducking` to disable music ducking and `--strict-assets` to stop if any referenced files are missing. The FFmpeg command is executed without a shell. FFmpeg must be installed separately; this repository does not bundle it.

This is an initial automatic mix, not a substitute for a final listening pass. It does not yet perform stereo panning, room reverb, detailed equalization, dialogue de-noising, true-peak compliance measurement or mastering for a specific distribution platform.


## Render a project package

After preparing the project's audio timeline and generating or supplying real WAV assets, render the final mix from Python:

```python
from production.audio_package import render_audio_package

result = render_audio_package(
    root=".",
    project_id="my-film",
    output_file="build/scene-to-shot/my-film/final_audio.wav",
)
print(result["output_file"])
```

The package renderer resolves project-relative asset paths against the Studio root, rejects missing/empty assets, prevents output paths from escaping the project, and writes an `audio_render_report.json`. It requires real audio assets and a locally installed FFmpeg binary; mock/simulated assets cannot be rendered as a real mix.
