# Wan2.1 1.3B on Kaggle Tesla T4: runtime decision

Status: **candidate only — no model downloads, ComfyUI installation, or video inference performed.**

Reviewed 2026-12-11 against the successful Kaggle GPU preflight, ComfyUI's published Wan example, ComfyUI's model registry, and current ComfyUI precision/runtime documentation.

## 1. Hardware already verified

The successful Kaggle GPU preflight (run 48876484789) reported:

- 2 × NVIDIA Tesla T4, each 15,360 MiB VRAM (15 GiB class).
- Compute capability 7.5 for T4 architecture.
- PyTorch 2.11.0+cu130 and CUDA 13.0.
- About 31.3 GiB system RAM.
- About 19.5 GiB free in /kaggle/working at the time of that run.

The two T4 cards do not automatically pool their VRAM. Treat a normal ComfyUI job as a single 15 GiB GPU job. The later no-download compatibility workflow was cancelled and has no report; this decision uses the earlier successful GPU preflight only.

## 2. Exact minimum model files for official ComfyUI Wan2.1 T2V 1.3B example

The official ComfyUI Wan example specifies these three files:

| Component | Exact filename | Published size |
|---|---|---:|
| Diffusion model | `wan2.1_t2v_1.3B_fp16.safetensors` | 2.84 GB |
| Text encoder | `umt5_xxl_fp8_e4m3fn_scaled.safetensors` | 6.74 GB |
| VAE | `wan_2.1_vae.safetensors` | 254 MB |
| **Total** | | **about 9.83 GB** |

Model directories:

- Diffusion model: `ComfyUI/models/diffusion_models/`
- Text encoder: `ComfyUI/models/text_encoders/`
- VAE: `ComfyUI/models/vae/`

The Comfy-Org model registry is the source for the individual file sizes. This total excludes ComfyUI itself, Python packages, temporary files, output clips, caches and download retries.

## 3. T4 precision caveat — do not assume FP8 acceleration

NVIDIA lists Tesla T4 at compute capability 7.5. ComfyUI's precision documentation describes FP8 formats as intended for newer GPU generations and exposes `--supports-fp8-compute` as an explicit override. Do **not** force that override on a T4.

The selected FP8 text-encoder file is a storage/weight-format choice; it does not prove that the T4 can execute native FP8 operations. ComfyUI has dtype fallback and offload logic, but the exact text-encoder load and execution path depends on the installed ComfyUI/PyTorch build. A real model-load/text-encode smoke test is still required before claiming compatibility.

The 1.3B diffusion model is the FP16 file. It avoids relying on native FP8 diffusion compute. Keep text-encoder offload enabled and use memory-saving ComfyUI settings; do not use `--gpu-only`.

## 4. Workflow availability and adapter compatibility

ComfyUI publishes an official Wan2.1 T2V graph at:

- https://github.com/comfyanonymous/ComfyUI_examples/blob/master/wan/text_to_video_wan.json

That published file is the **ComfyUI UI workflow format** intended to be opened in the ComfyUI interface. The Studio's `ComfyUIWorkflowVideoAdapter` submits an **API-format prompt graph** to `POST /prompt`. These formats are not interchangeable.

The Studio therefore still needs a verified API-format template with:
- Wan 1.3B UNET loader, Wan UMT5 CLIP loader, and Wan VAE loader.
- Prompt and negative-prompt conditioning.
- Wan-compatible latent-video node and sampler.
- A video output node whose history result is recognized by the Studio adapter.
- Explicit bindings for prompt, negative prompt, seed, width, height and frame count.

The official example is a useful source graph, not yet a ready-to-run Studio template. Do not submit it directly to the Studio adapter.

## 5. Disk and runtime decision

The model files alone are about 9.83 GB. Against the previously observed 19.5 GiB free working volume, that leaves roughly 9 GiB before ComfyUI, dependencies, temporary allocations, caches and outputs. This is too tight to approve a full setup without first designing a low-duplication install and checking actual package footprint.

The earlier official model card's 8.19 GB VRAM figure is a reference result, not a guarantee for a Tesla T4, this ComfyUI version, or a particular frame count. A 5-second, 480p generation is not yet verified on the T4.

## 6. Current decision

**Do not download the 9.83 GB model set yet.** First prepare and statically validate the Studio's Wan API workflow template and an installation plan that avoids duplicate model/cache copies. Then, only if the runtime footprint fits the Kaggle storage budget, run one bounded model-load and very-short video test.

A successful GPU preflight, a passing CI test, a downloaded checkpoint, or a ComfyUI queue response is not proof of working video generation. Operational status requires a completed, playable video file inspected with FFprobe and visually reviewed.

## Sources

- ComfyUI official Wan example and model file guidance: https://github.com/comfyanonymous/ComfyUI_examples/blob/master/wan/README.md
- Official ComfyUI Wan T2V graph: https://github.com/comfyanonymous/ComfyUI_examples/blob/master/wan/text_to_video_wan.json
- Comfy-Org model registry and file sizes: https://github.com/Comfy-Org/ComfyUI-Manager/blob/main/model-list.json
- NVIDIA GPU compute capability list: https://developer.nvidia.com/cuda/gpus
- ComfyUI precision and memory flags: https://github.com/Comfy-Org/docs/blob/main/development/comfyui-server/startup-flags.mdx
- ComfyUI model dtype and fallback implementation: https://github.com/Comfy-Org/ComfyUI/blob/master/comfy/model_management.py
- Wan2.1 official model card: https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B
