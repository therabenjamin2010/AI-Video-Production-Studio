# Audio timeline and synchronization

The audio timeline builder combines screenplay dialogue, shot durations and the dialogue synthesis manifest into a project-level timeline.

## Run

```bash
python -m audio.timeline build/storyboard/scenes.json \
  build/storyboard/shots.json build/dialogue_audio_manifest.json \
  --output build/audio_timeline.json
```

## Timing behavior

- Generated WAV duration is used when present in the synthesis manifest.
- If no audio file exists, dialogue duration is estimated from word count (default 145 words/minute plus a short line allowance). Estimates are clearly marked.
- Dialogue lines are placed sequentially in screenplay order on character-specific tracks.
- Each line is associated with the shot containing its midpoint, when shot timing is available.
- Scene timelines are concatenated in screenplay order.
- Shot-level ambience, music and sound-effect cues become planned events covering the shot window. These are not audio files and require licensed/source assets.

Warnings identify dialogue that runs beyond a scene's planned duration and mismatches between scene and shot totals. The timeline does not perform forced time-stretching, lip-sync analysis, overlapping dialogue, pause-aware acting, audio mixing, loudness normalization or final rendering. Editorial review remains required.
