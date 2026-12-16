# Ready-to-use production profiles

These profiles encode the Studio's two short-form/long-form production formats.

## Cooking Shorts

- Config: `cooking-shorts.json`
- Target: 60 seconds, 10 scenes × 6 seconds
- Canvas: vertical 9:16, 30 fps
- Look: authentic smartphone UGC footage in a natural kitchen
- Voice: keep narration as a separate voiceover track in the script; TTS remains mock until a local voice runtime is configured.

## Stickman Explainers

- Config: `stickman-explainer.json`
- Target: 700 seconds (11 minutes 40 seconds), 70 scenes × 10 seconds
- Canvas: landscape 16:9, 24 fps
- Look: hand-inked 2D stick-figure animation
- Narration target: 22–25 words per scene. The screenplay must contain the narration text; this profile does not invent or pad narration.

## Use

1. Copy the selected JSON profile into the Studio project configuration workflow.
2. Replace the `screenplay` placeholder with the path to your actual Fountain/plain-text screenplay.
3. Keep the mock backends while planning and testing. They create labelled placeholders, not real AI media.
4. Only change a backend to ComfyUI/Piper after the corresponding local server, model files and workflow pass the Studio readiness checks.

The profiles do not start generation, approve jobs, download model weights, or require a paid service. They are production settings, not proof that the corresponding media engines are installed.
