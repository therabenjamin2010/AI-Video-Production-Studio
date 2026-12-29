# Video generation quality modes

The Studio provides two request profiles:

- Balanced Quality & Speed (balanced): 832×480 at 16 fps by default.
- Maximum Quality (maximum): 1280×720 at 24 fps by default; this requests more pixels and frames and generally requires more GPU memory and time.

These are portable request settings, not model presets. A ComfyUI workflow must bind width, height, and fps or frames for the settings to affect inference. The generic request schema does not yet expose a portable inference-steps binding, so this feature does not guess one.

The selector does not install/download a model, automatically select a model, start generation, or bypass exact-workflow readiness checks. Use Maximum only when the selected model, workflow and hardware pass readiness. Explicit per-job width, height and FPS overrides take precedence. Balanced is the default.
