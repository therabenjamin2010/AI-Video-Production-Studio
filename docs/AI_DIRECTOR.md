# AI Director Planning Layer

The first director-planning layer is integrated into the screenplay pipeline. It creates editable scene- and shot-level recommendations from screenplay text.

## Output

The pipeline now writes `director_plan.json` alongside the other storyboard artifacts. It includes:
- inferred dramatic mood and a transparent signal-confidence estimate;
- scene lighting and performance direction;
- music direction for the scene;
- shot camera rationale and continuity instructions;
- inferred ambience and sound-effect cue suggestions;
- transition intent and review flags.

The inferred sound cues are also attached to each shot's `sound` list so the existing sound-design matcher can consider them.

## Run

```bash
python -m storyboard.pipeline examples/sample-screenplay.fountain \
  --project-id sample-short-film \
  --script-id screenplay-v1 \
  --title "The Last Light" \
  --output-dir build/storyboard
```

Standalone director-plan generation is also available:

```bash
python -m production.director build/storyboard/scenes.json build/storyboard/shots.json \
  --output build/director_plan.json
```

## Important capability boundary

This version is transparent, deterministic, keyword/rule-based planning. It does not call an LLM, interpret subtext reliably, watch generated footage, or generate media. The confidence value measures lexical signal density, not calibrated model confidence. Every creative recommendation is marked for director review. Later, an optional local open-source language model can propose richer interpretations, but its output should remain reviewable and must not silently overwrite approved continuity or character/voice locks.
