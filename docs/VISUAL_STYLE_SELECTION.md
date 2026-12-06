# Visual Style Selection

The production pipeline supports project-level visual style selection, custom descriptions, optional scene-level preset overrides, hybrid component declarations, and a style-strength value. The selection is stored in `visual_style.json` and applied to both image and video prompts in `shots.json`.

## Presets

- `cinematic_photoreal` — cinematic photorealism.
- `stylized_3d` — stylized 3D animation.
- `photoreal_3d` — physically based photorealistic 3D.
- `2d_animation` — 2D animation.
- `anime` — anime.
- `documentary` — documentary realism.
- `stop_motion` — handcrafted stop motion.
- `motion_graphics` — designed motion graphics.
- `balanced_hybrid` — realistic footage + 3D + motion graphics (default).

## Use

The screenplay pipeline defaults to the balanced hybrid style:

```bash
python -m storyboard.pipeline examples/sample-screenplay.fountain \
  --project-id sample-short-film --title "The Last Light" \
  --visual-style balanced_hybrid
```

Choose another preset with `--visual-style cinematic_photoreal`, `stylized_3d`, `anime`, etc. Custom style:

```bash
python -m storyboard.pipeline screenplay.fountain --project-id film-01 \
  --visual-style custom --custom-style-description "Hand-painted miniature worlds with warm tungsten lighting"
```

Use `--style-strength 0.7` to control how prominently the style is expressed in prompts. This value is prompt metadata; it is not a calibrated model parameter. A project may also supply a JSON style configuration through the Python API to define scene overrides and hybrid components.

## What this does and does not do

The pipeline writes `visual_style.json`, adds the selected style description to every shot's image and video prompt, adds preset-specific negative constraints, and records the selected style ID/label/strength per shot. Scene overrides are supported by the configuration API. Hybrid components are recorded for creative planning; a future director stage can assign specific components to specific shots.

This is prompt conditioning, not a guarantee that a model will render the style accurately. Different checkpoints and ComfyUI workflows interpret style language differently. No image/video inference or preview rendering is performed by the style-selection stage itself. A preview requires running a compatible generation backend and reviewing its output.
