# Automated sound design and music matching

This stage selects existing local sound assets for each scene and shot. It is an automated **asset-matching** system, not an audio-generation model.

## Run

Create a catalog JSON file (see `examples/audio-asset-catalog.json`), then run:

```bash
python -m audio.sound_design build/storyboard/scenes.json \
  build/storyboard/shots.json examples/audio-asset-catalog.json \
  --output build/sound_design_plan.json
```

Each catalog record contains:
- `asset_id`: stable unique identifier
- `kind`: `music`, `ambience`, or `sound_effect`
- `path`: path to the local audio file
- `tags`, `moods`, and optional `genres`: matching metadata
- `license_status`: must be `verified` to be eligible
- `license_name` and `attribution`: provenance to retain in production

The matcher infers a broad scene mood from screenplay text, selects one background score per scene, matches explicit shot cues, and infers a small set of common effects from shot action (footsteps, doors, weather, vehicles, gunshots, glass, wind, fire and water). A missing match is reported instead of silently substituting an unrelated sound.

## Important limits

- Audio files must already exist at the catalog paths; this stage does not download or synthesize them.
- Mood inference and keyword matching are deterministic heuristics, not semantic understanding by a trained model.
- Only records explicitly marked `license_status: verified` are eligible. This flag is an operator assertion, not an independent legal verification. Check the source license and commercial-use terms yourself.
- Music looping, crossfades, dialogue ducking, mixing and mastering are handled by a later audio-rendering stage.
- A later optional local generative backend can create bespoke effects or score, but must be evaluated for model weights, dependency and output licensing before use.
