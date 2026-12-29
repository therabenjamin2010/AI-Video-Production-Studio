# Video generation quality modes

The Studio provides two request profiles:

- Balanced Quality & Speed (balanced): 832×480 at 16 fps, with workflow-specific sampling effort.
- Maximum Quality (maximum): 832×480 at 16 fps for the current Wan 2.1 1.3B T2V workflow, with more sampling effort (12 vs. 6 steps). The model-specific profile is provisional and has not been benchmarked.

These combine request settings with a workflow-declared model profile. A ComfyUI workflow must bind width, height, and fps or frames for the settings to affect inference. Sampling steps are model/workflow-specific. The Wan 2.1 1.3B workflow declares its own `quality_profiles` and binds KSampler steps explicitly. Other workflows must declare their own supported profiles; the adapter does not assume that step counts transfer between models.

The selector does not install/download a model, automatically select a model, start generation, or bypass exact-workflow readiness checks. Use Maximum only when the selected model, workflow and hardware pass readiness. Explicit per-job width, height and FPS overrides take precedence. Balanced is the default.

The current Wan 2.1 1.3B maximum mode is not a claim of hyper-realism or maximum possible model quality. It only increases sampling effort. No T4 runtime benchmark or generated-clip visual review has been completed.

## Wan 2.2 TI2V-5B ComfyUI pathway

The Studio now includes `workflows/wan2.2_ti2v_5b_t2v_api.json`, an API-format text-to-video graph based on the official Comfy-Org Wan 2.2 TI2V-5B native workflow. Select **Wan 2.2 TI2V 5B** in the unified generation launcher to select this graph. The 2.2 model supports both T2V and I2V, but this first graph deliberately enables T2V only; I2V needs a separate reference-image input graph and upload binding.

Required ComfyUI model files (download separately; Studio does not download them):
- `diffusion_models/wan2.2_ti2v_5B_fp16.safetensors` (~9.31 GB)
- `vae/wan2.2_vae.safetensors` (~1.31 GB)
- `text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors` (~6.27 GB)

The official ComfyUI guide says the 5B workflow should fit on 8 GB VRAM with native offloading. This is guidance, not a guarantee for every runtime. The maximum profile requests 1280×704 at 24 FPS and 20 sampling steps; the balanced profile requests 832×480 at 16 FPS and 12 steps. Both are capped at 33 frames (approximately 1.3 seconds at 24 FPS or 2 seconds at 16 FPS). Run local ComfyUI workflow validation, exact model matching, hardware advice and the pre-generation readiness gate before starting a job. The Studio does not claim runtime success or visual quality until an actual clip is generated and reviewed.
