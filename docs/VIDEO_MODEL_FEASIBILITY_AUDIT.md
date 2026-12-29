# Video Model Feasibility Audit (2026-12-29)

## Decision

Do not replace the current video backend or add another generation adapter yet. Keep the existing provider-neutral ComfyUI workflow adapter as the single execution path. The current evidence does not justify downloading or selecting a new model for the free two-T4 workflow.

This audit records the strongest candidates found and the integration blockers so that later work does not repeat the same model survey or accidentally promise photorealism.

## Candidate findings

### HunyuanVideo 1.5 — best candidate for a later controlled pilot

Official Comfy-Org model package: https://huggingface.co/Comfy-Org/Hunyuan-Video-1.5

Official ComfyUI image-to-video workflow: https://github.com/Comfy-Org/workflow_templates/blob/main/templates/video_hunyuan_video_1.5_720p_i2v.json

The published package includes a 480p I2V FP8 diffusion checkpoint of about 8.33 GB, a 480p I2V FP16 checkpoint of about 16.65 GB, a Qwen 2.5 VL 7B FP8 text encoder of about 9.38 GB, a ByT5 encoder of about 0.44 GB, SigCLIP vision of about 0.86 GB, and a VAE of about 2.52 GB. The FP8 route therefore still needs roughly 21.5 GB of these core files before optional models and runtime overhead. The 720p workflow is also available, but it is not a sensible first test on the currently documented free T4 environment.

The read-only capability check currently targets the exact 480p step-distilled FP8 candidate `hunyuanvideo1.5_480p_i2v_step_distilled_fp8_scaled.safetensors` (about 8.34 GB), alongside the required text/vision/VAE files. This is a model-inventory target only; it is not yet paired with a validated API workflow in this repository. The 480p distilled configuration's candidate settings (CFG 1 and flow shift 7, with the documented short-step options) must be verified against the exact upstream model instructions and installed node schemas before use.

**Do not confuse that candidate with the linked official 720p visual workflow.** Inspection of `video_hunyuan_video_1.5_720p_i2v.json` at Comfy-Org/workflow_templates shows its active I2V branch loads `hunyuanvideo1.5_720p_i2v_fp16.safetensors` (listed in the template at about 15.51 GB), with Qwen/ByT5 text encoders, SigCLIP vision and the Hunyuan VAE. The 1080p super-resolution branch is disabled in the template (node mode 4), and the active scheduler is configured for 20 steps. The workflow's notes describe original 720p I2V settings of CFG 6, shift 7 and 50 steps; these differ from the 480p distilled candidate. This visual-editor JSON is still not the API-prompt workflow required by this repository's adapter. We have not converted or executed it.

Important integration facts:
- The linked upstream 720p workflow is a ComfyUI visual-editor workflow (nodes / links), not the API-prompt object consumed by this repository's ComfyUIWorkflowVideoAdapter.
- Its active I2V branch uses the 720p FP16 checkpoint and a 20-step scheduler by default; it is not the 480p step-distilled FP8 pilot candidate checked by the current inventory helper.
- It uses Hunyuan-specific nodes such as HunyuanVideo15ImageToVideo, plus model selectors and text/vision encoders that must be present in the target ComfyUI runtime.
- The optional 1080p super-resolution branch is disabled in the official template and should remain disabled for a first pilot.
- The model package is distributed under the Tencent Hunyuan Community license, not Apache-2.0. Review the current license before commercial use.

Conclusion: technically interesting and image-to-video capable, but not a drop-in replacement. It merits a bounded pilot only after an operator confirms sufficient disk, RAM/VRAM, installed node schemas and model files. No download or GPU run is authorized by this audit.

#### HunyuanVideo 1.5 480p step-distilled workflow integration

The Studio now has a dedicated model-family profile in the existing ComfyUI workflow builder. It does not invent or bundle a node graph. An operator must supply a genuine ComfyUI API-format export containing the exact step-distilled checkpoint and a connected `LoadImage` → `HunyuanVideo15ImageToVideo.start_image` path.

The builder requires explicit bindings for the prompt, dimensions, frame count, reference image, sampler steps, CFG and flow shift. It rejects a different checkpoint filename, missing Hunyuan I2V node, disconnected reference image, or missing sampler bindings. The generated template declares two existing Studio quality modes:
- Balanced Quality & Speed: 8 steps, CFG 1, flow shift 7.
- Maximum Quality: 12 steps, CFG 1, flow shift 7.

Both profiles are capped at 33 frames at 848×480 / 24 fps. These are conservative pilot bounds, not a claim of verified performance or production throughput. The profile is based on Tencent's documented step-distilled settings; exact node input names and graph topology still must be confirmed by inspecting the supplied API export and the target ComfyUI `/object_info` response.

The builder marks the task as image-to-video and declares the start-image conditioning topology so the existing adapter's reference-connection gate can verify the graph. It continues to use the existing ComfyUI adapter and existing quality-mode selection; no parallel runner was added.

**ComfyUI schema cross-check:** the official built-in `HunyuanVideo15ImageToVideo` schema requires `positive`, `negative`, and `vae` conditioning links; `width`, `height`, `length`, and `batch_size`; and accepts optional `start_image` and `clip_vision_output`. The start-image node uses a temporal length of `1 + 4n`, so the Studio template now declares `{multiple: 4, offset: 1}` and rounds a requested 32 frames up to 33 rather than submitting an invalid length. This source-level schema check is not a substitute for querying the installed server's `/object_info` endpoint.

**Status:** code-level gates and unit tests added; no official 480p API workflow is bundled, no live ComfyUI node-schema validation has been performed, and no Hunyuan checkpoint was downloaded or executed. A successful template build is not runtime compatibility or visual-quality evidence.

## LTX-2.5 — not a practical current free-runtime target

Official model: https://huggingface.co/Lightricks/LTX-2.5

The official repository is auto-gated and reports roughly 298.7 GB of stored files. The community GGUF quantization is about 21.0 GB by itself: https://huggingface.co/unsloth/LTX-2.5-GGUF

This is not a realistic download or test target under the current storage, mobile-data and free T4 constraints. Its license is not labelled as a standard permissive license in the Hub metadata; inspect the official terms before any commercial deployment.

### Legacy LTX-Video 0.9.x

The official legacy project lists 2B distilled variants as lower-memory options and 13B variants for higher quality, but the official documentation does not establish a verified fit or quality advantage for this project's exact free T4 runtime: https://github.com/Lightricks/LTX-Video

Do not add it as a selectable production model based only on model-card claims. It needs an exact ComfyUI workflow, installed model inventory, and a reviewed sample clip first.

## Current project constraints that remain authoritative

- The repository's real video execution path is the existing ComfyUIWorkflowVideoAdapter, which intentionally consumes an explicit API workflow template.
- The adapter validates that an I2V reference image reaches the declared model input; it does not infer or fabricate model-specific graph topology.
- The project has previously generated a valid Wan 2.1 T4 clip, but visual review found stylization and artifacts. That result is not evidence of photorealistic quality.
- A passing technical smoke test is not visual-quality approval.
- Do not start model downloads, hosted GPU jobs, or generation jobs without explicit user authorization.

## Recommended next engineering sequence

1. Preserve the current adapter and quality-mode architecture; do not create a parallel model runner.
2. When a compatible runtime is available, inspect ComfyUI's installed node schemas and model inventory read-only.
3. Convert or obtain an API-format HunyuanVideo 1.5 480p I2V workflow only after verifying the installed ComfyUI core version and required nodes.
4. Run readiness validation and inspect exact model-file sizes/free disk before downloading anything.
5. Obtain explicit approval for a single short I2V smoke test.
6. Inspect the resulting MP4 visually and compare it with the prior Wan 2.1 sample. Only then decide whether Hunyuan merits a selectable model profile.

Until those gates pass, keep the current model/workflow user-configurable and report visual quality as unverified.

## Stable Video Diffusion XT 1.1 — completed T4×2 reference pilot

Workflow run #16 completed successfully on 2026-12-29. The recovered MP4 was inspected. The pilot used `stabilityai/stable-video-diffusion-img2vid-xt-1-1`, Diffusers 0.32.2, Transformers 4.47.1 and Accelerate 1.2.1; it generated 25 frames at 1024×576 / 7 fps (about 3.57 seconds) with 20 inference steps, motion bucket 127, noise augmentation 0.02 and decode chunk size 1. The recorded inference time was 388.98 seconds on the two-T4 Kaggle runtime. The inspected sample retained a recognizable squirrel and branch across sampled frames, with subtle motion. This is a single short pilot, not evidence of general photorealism, long-form continuity, throughput or production reliability.

### Existing-runner adapter integration

An optional `svd-xt-diffusers` backend now implements the existing `VideoGenerationAdapter` request/result contract and is selectable through `generation.video_runner`. It is deliberately local-cache-only: `from_pretrained(..., local_files_only=True)` prevents implicit checkpoint downloads. It requires CUDA, a local reference image, and the existing Diffusers stack. It uses the exact pilot baseline (25 frames, 20 steps, 1024×576, 7 fps, motion bucket 127, noise augmentation 0.02, decode chunk size 1), CPU offload and UNet forward chunking.

The adapter currently exposes only the verified Balanced profile. Maximum Quality is explicitly rejected until a higher-effort profile has been tested and visually reviewed. The model is image-conditioned; the storyboard text prompt is not used by SVD XT inference. One reference image is required per shot. The backend does not add text-to-video capability, audio, multi-shot identity guarantees or automatic model downloads.

### Remaining gates

- The adapter has not yet been run inside the Studio's own live GPU runtime; the successful Kaggle notebook pilot is separate evidence.
- The exact immutable model revision from the successful pilot must be pinned before reproducible production deployment.
- A local cache containing the model weights and compatible dependencies is required; no model files are downloaded by this integration.
- The UI/backend configuration and project-level model readiness need a separate pass before non-CLI users can select it.
- Commercial use remains subject to the current Stability AI model license and terms; review them before commercial deployment.
- The 3.57-second sample is a feasibility demonstration, not a production quality sign-off.
