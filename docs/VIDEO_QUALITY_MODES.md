# Video generation quality modes

The Studio provides two request profiles:

- Balanced Quality & Speed (balanced): 832×480 at 16 fps, with workflow-specific sampling effort.
- Maximum Quality (maximum): 832×480 at 16 fps for the current Wan 2.1 1.3B T2V workflow, with more sampling effort (12 vs. 6 steps). The model-specific profile is provisional and has not been benchmarked.

These combine request settings with a workflow-declared model profile. A ComfyUI workflow must bind width, height, and fps or frames for the settings to affect inference. Sampling steps are model/workflow-specific. The Wan 2.1 1.3B workflow declares its own `quality_profiles` and binds KSampler steps explicitly. Other workflows must declare their own supported profiles; the adapter does not assume that step counts transfer between models.

The selector does not install/download a model, automatically select a model, start generation, or bypass exact-workflow readiness checks. Use Maximum only when the selected model, workflow and hardware pass readiness. Explicit per-job width, height and FPS overrides take precedence. Balanced is the default.

The current Wan 2.1 1.3B maximum mode is not a claim of hyper-realism or maximum possible model quality. It only increases sampling effort. No T4 runtime benchmark or generated-clip visual review has been completed.
