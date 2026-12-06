# Audio timeline and synchronization

The audio timeline builder combines screenplay dialogue, shot durations and the dialogue synthesis manifest into a project-level timeline.

## Run

First create a sound-design selection plan from a local audio catalog:

```bash
python -m audio.sound_design build/storyboard/scenes.json \
  build/storyboard/shots.json examples/audio-asset-catalog.json \
  --output build/sound_design_plan.json
```

Then build the synchronized timeline with the selected assets:

```bash
python -m audio.timeline build/storyboard/scenes.json \
  build/storyboard/shots.json build/dialogue_audio_manifest.json \
  --sound-design-plan build/sound_design_plan.json \
  --output build/audio_timeline.json
```

See [Automated Sound Design](SOUND_DESIGN.md) for the catalog format and matching behavior.

## Timing behavior

- Generated WAV duration is used when present in the synthesis manifest.
- If no dialogue audio file exists, duration is estimated from word count (default 145 words/minute plus a short line allowance). Estimates are clearly marked.
- Dialogue lines are placed sequentially in screenplay order on character-specific tracks.
- Each line is associated with the shot containing its midpoint, when shot timing is available.
- Scene timelines are concatenated in screenplay order.
- With a sound-design plan, matched music, ambience and effects are inserted as asset-backed events with local file paths and license/attribution metadata. Unmatched cues remain visible and generate warnings.
- Without a sound-design plan, shot-level sound cues remain planned events.

The timeline does not perform forced time-stretching, lip-sync analysis, overlapping dialogue, pause-aware acting, audio mixing, loudness normalization, music looping, crossfades or final rendering. Editorial review remains required.
