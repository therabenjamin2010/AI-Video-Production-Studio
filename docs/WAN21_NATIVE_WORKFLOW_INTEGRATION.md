# Wan2.1 T2V 1.3B: native ComfyUI workflow

Status: **workflow identified and mirrored; runtime not installed or tested**.

## Official workflow found

The official Comfy-Org workflow template repository contains `templates/text_to_video_wan.json`. It uses ComfyUI core nodes only and includes a native `CreateVideo -> SaveVideo` output path. The Studio now mirrors that source graph at:

`workflows/wan2.1_t2v_1.3b_native_ui.json`

- Upstream: https://github.com/Comfy-Org/workflow_templates/blob/main/templates/text_to_video_wan.json
- Upstream blob SHA: `746c1fc5a4771853a1f0d169d861aaeb44102317`
- Upstream node count: 11
- Node classes: CLIPLoader, CLIPTextEncode, CreateVideo, EmptyHunyuanLatentVideo, KSampler, ModelSamplingSD3, SaveVideo, UNETLoader, VAEDecode, VAELoader
- Custom nodes in the graph: none.

## Exact model selectors

| Component | Filename | Target folder |
|---|---|---|
| Diffusion model | `wan2.1_t2v_1.3B_fp16.safetensors` | `ComfyUI/models/diffusion_models/` |
| Text encoder | `umt5_xxl_fp8_e4m3fn_scaled.safetensors` | `ComfyUI/models/text_encoders/` |
| VAE | `wan_2.1_vae.safetensors` | `ComfyUI/models/vae/` |

The upstream workflow sets 832×480, 33 frames and 16 FPS as its starter configuration. For the first constrained smoke test, we should lower frame count and sampling steps only after confirming the current node schemas and model behavior; don't assume the stock settings are T4-safe.

## Output path

The official graph uses ComfyUI core's `CreateVideo` and `SaveVideo` nodes. This avoids the previously considered VideoHelperSuite dependency for the first native workflow. It produces a video file (container/codec behavior depends on the SaveVideo settings and installed FFmpeg support).

## Important integration distinction

The mirrored file is a **ComfyUI UI workflow graph**, not the API prompt JSON consumed by `generation.video_runner --workflow-template`. Do not pass it directly to the Studio runner. The next integration task is to produce a separate API-format template from the same verified graph and bind the prompt, seed, width, height, frame count/FPS, and output prefix to the actual API node input names.

## Disk and runtime gate

The model files alone are approximately 9.83 GB decimal using the currently published FP16 diffusion / FP8 text encoder / VAE sizes. Kaggle preflight observed approximately 19.5 GiB free working disk. ComfyUI source, Python dependencies, package caches, temporary model copies and output files still need space. Therefore this workflow discovery does **not** authorize or trigger a download. Pin a ComfyUI commit and estimate the full disk footprint before installing anything.

## What has and has not been verified

- Verified by source inspection: official workflow exists; it is native-node-only; its three model filenames and output nodes are explicit.
- Not verified: ComfyUI installation on Kaggle, exact model files present, model loading on Tesla T4, API workflow conversion, video inference, MP4/WEBM playback or Studio localization.
- No Kaggle run was started and no model weights were downloaded.


## Candidate ComfyUI source pin

A source snapshot at ComfyUI commit `35415aed11de69d5aee991790e29648e3dabfacd` was inspected on 2026-12-11. Its `comfy_extras/nodes_video.py` defines both `CreateVideo` and `SaveVideo`, and its API schemas include the inputs used by the mirrored graph. Treat this as a **candidate reproducible pin**, not as a runtime-validated installation. Before installing, confirm the pinned checkout's dependency compatibility with Kaggle Python 3.13 / CUDA PyTorch 2.11 and validate the workflow against its live `/object_info` response.

The inspected native `SaveVideo` implementation returns a `PreviewVideo` UI record. ComfyUI serializes `PreviewVideo` history metadata under the `images` key, even though the file is an MP4/WebM video. The Studio adapter was updated to recognize video extensions under that history key while rejecting still-image extensions. GitHub Actions Python tests passed for the resulting change.
