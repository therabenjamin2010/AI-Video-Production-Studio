# Wan 1.3B on Kaggle Tesla T4: runtime decision

Date: 2026-12-11

Status: **candidate, not approved for download or generation**.

## Hardware actually observed

The successful Kaggle GPU preflight observed two Tesla T4 devices, each with 15,360 MiB VRAM, and approximately 19.5 GiB free in `/kaggle/working`. The two GPUs do not automatically pool VRAM; the current single-GPU workflow must fit on one T4.

NVIDIA documents T4 support for FP16/FP32 mixed precision, INT8 and INT4. Its published T4 specification does not list FP8 tensor-core support. Therefore an FP8 checkpoint may be storable and may be loadable through software conversion, but it must not be assumed to receive native FP8 acceleration on T4. The exact ComfyUI loader behavior needs a model-load test.

## Exact minimal text-to-video model files

The current Comfy-Org model listing identifies these files for the 1.3B text-to-video path:

| Component | File | Published size |
|---|---|---:|
| Diffusion model | `wan2.1_t2v_1.3B_fp16.safetensors` | 2.84 GB |
| Text encoder (FP8 scaled) | `umt5_xxl_fp8_e4m3fn_scaled.safetensors` | 6.74 GB |
| VAE | `wan_2.1_vae.safetensors` | 254 MB |

Approximate total: **9.83 GB decimal**, excluding ComfyUI, custom nodes, Python packages, caches, temporary files and generated clips. The FP16 text encoder alternative is listed at 11.4 GB, which would make the model files alone about 14.5 GB.

These published sizes are from ComfyUI-Manager's model list and can change; exact byte counts must be checked immediately before any download.

## Compatibility interpretation

- The 1.3B diffusion checkpoint is FP16, matching a precision T4 hardware supports.
- The smaller text encoder is FP8 scaled. T4 has no native FP8 tensor-core path in NVIDIA's published precision list. A compatible loader may cast/dequantize it, but that may change memory use, speed and compatibility. This is not yet proven on our runtime.
- The FP16 text encoder avoids FP8, but its 11.4 GB size makes the disk budget impractical for the current 19.5 GiB Kaggle working volume once the application stack and temporary files are included.
- The two T4 devices must not be treated as a single 30 GB GPU. Multi-GPU model parallelism is not configured in this Studio workflow.
- The published 1.3B model card's VRAM claim is not a measured result on our exact Kaggle T4 + ComfyUI stack.

## Decision / next gate

**Do not download the 9.83 GB set yet. Do not install the full ComfyUI stack yet.**

The code inspection reduces the FP8 concern: ComfyUI has generic FP8 weight handling and fallback casting, so the FP8 text encoder remains the preferred candidate over the 11.4 GB FP16 encoder. But only a model-load and inference test on the actual T4 can prove the end-to-end path. Before download, pin a ComfyUI revision and validate the new native API workflow against that build's `/object_info`. The official native Wan2.1 T2V 1.3B UI and API graphs are now mirrored in `workflows/wan2.1_t2v_1.3b_native_ui.json` and `workflows/wan2.1_t2v_1.3b_native_api.json`. The API graph uses core nodes only and writes through `CreateVideo` → `SaveVideo`. The remaining pre-download gate is a pinned-runtime dependency and disk-footprint calculation, including packages, caches, temporary files and output.

If no safe precision/runtime path fits the available T4 and disk, change model/runtime strategy rather than repeatedly retrying Kaggle.

## References

- NVIDIA T4 specifications: https://www.nvidia.com/en-us/data-center/tesla-t4/
- Comfy-Org Wan2.1 ComfyUI model files and Apache-2.0 repository licence: https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged
- ComfyUI-Manager model catalogue (published file sizes): https://github.com/Comfy-Org/ComfyUI-Manager/blob/main/model-list.json
- ComfyUI model-management dtype and casting logic: https://github.com/Comfy-Org/ComfyUI/blob/master/comfy/model_management.py
- Example Wan2.1 T2V 1.3B workflow (third-party; includes MagCache and VideoHelperSuite): https://github.com/Zehong-Ma/ComfyUI-MagCache/blob/main/examples/wan2.1_t2v.json
- Official Wan2.1 1.3B model card: https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B


## Native workflow discovery (2026-12-11)

The official ComfyUI Wan 2.1 Text-to-Video workflow was located. It uses the three model files listed above and native core nodes, including `CreateVideo` and `SaveVideo`; VideoHelperSuite and MagCache are not required by this graph. The official workflow's standard settings are 832×480, 81 frames and 16 FPS. The Studio API wrapper uses 33 frames and 6 sampling steps for a bounded smoke-test attempt, not a quality benchmark.

The Studio now stores both the official UI graph and a separate API-format graph. The latter was adapted from ComfyUI's published API graph. It has not yet been compared against a running local `/object_info` endpoint, and no model load or video inference has occurred. The next gate is to pin a ComfyUI revision that contains the required native nodes, validate all API inputs, and estimate the full disk footprint. Do not launch a download or Kaggle job until those checks pass.

Additional official sources:
- Official ComfyUI Wan 2.1 T2V workflow and model files: https://comfy.org/hub/workflows/wan-2-1-text-to-video-105559626c80/
- Official ComfyUI native workflow template: https://github.com/Comfy-Org/workflow_templates/blob/main/templates/text_to_video_wan.json


## Kaggle / ComfyUI source compatibility review (2026-12-11)

### Software compatibility

The successful Kaggle GPU preflight reported Python 3.13.16 and PyTorch 2.11.0+cu130 with CUDA available on both Tesla T4 devices. The ComfyUI installation guide currently states Python 3.13 is well supported and recommends cu130-or-newer PyTorch for NVIDIA 20-series-and-newer GPUs. This is a good documented software-version match; the successful CUDA FP16 matrix smoke test also confirms the preflight's PyTorch CUDA runtime can execute on each T4. It does not test ComfyUI or Wan.

Candidate ComfyUI source pin: `35415aed11de69d5aee991790e29648e3dabfacd`. At this exact commit, source inspection confirms:
- `UNETLoader` accepts the Wan 1.3B diffusion checkpoint and supports the default weight-dtype option.
- `CLIPLoader` supports `type="wan"` and `device="default"|"cpu"` for the UMT5 text encoder.
- The source includes native `CreateVideo` and `SaveVideo` nodes and the Wan extension.
- `requirements.txt` declares frontend/template packages, `av>=17.1.0`, `comfy-aimdo==0.6.2`, `comfy-kitchen==0.2.43`, and other runtime dependencies.

The Kaggle preflight package list already includes Torch, Diffusers, Transformers 5.20.2, Accelerate and Safetensors. Transformers and Safetensors meet the minimums in this ComfyUI requirements file. However, the preflight did not verify all ComfyUI dependencies; in particular it did not establish that `torchvision`, `av`, `comfy-aimdo`, `comfy-kitchen`, the frontend package, or every other requirement is installed. A targeted package inventory/install plan remains necessary. Avoid reinstalling Torch; retain the known-working CUDA build if the pinned ComfyUI dependencies permit it.

### Storage budget

Observed Kaggle working-disk free space: about 19.5 GiB (about 20.9 GB decimal).

Known large items:
- Three Wan model files (FP16 diffusion + FP8 UMT5 + VAE): approximately 9.83 GB decimal.
- ComfyUI repository GitHub-reported size: approximately 110 MB (repository-size metadata, not a measured extracted working-tree size).
- Remaining nominal space after only these items: approximately 11.0 GB decimal, before Python packages, caches, temporary downloads, output clips and logs.

This is **not yet a guaranteed-safe disk budget** because package and temporary-download sizes have not been measured in the target Kaggle runtime. The FP16 UMT5 alternative (11.4 GB alone) is rejected for this disk plan. Do not fetch the 9.83 GB model set until the remaining package footprint and cache strategy are measured. If the exact package plan cannot preserve a practical scratch margin, stop rather than attempting a partial model download.

### Decision

Software versions look promising and the native node classes are present in the pinned source. This does not prove a complete install, model load, or video inference. The next safe step is a short **dependency-only, no-model** inventory/size check using already available Kaggle environment data or a bounded dry-run. No GPU model execution is needed for that check. The previous long-running Kaggle compatibility run is not to be repeated.

Sources:
- ComfyUI installation guidance: https://github.com/Comfy-Org/ComfyUI/blob/master/docs/installation.md
- Pinned ComfyUI requirements: https://raw.githubusercontent.com/Comfy-Org/ComfyUI/35415aed11de69d5aee991790e29648e3dabfacd/requirements.txt
- Pinned native Wan loader source: https://raw.githubusercontent.com/Comfy-Org/ComfyUI/35415aed11de69d5aee991790e29648e3dabfacd/nodes.py
- Pinned video nodes: https://raw.githubusercontent.com/Comfy-Org/ComfyUI/35415aed11de69d5aee991790e29648e3dabfacd/comfy_extras/nodes_video.py

## Dependency footprint gate (2026-12-11)

The pinned ComfyUI `requirements.txt` was fetched and reviewed. It declares the following runtime packages (plus optional packages shown separately upstream):

| Dependency group | Requirements | Kaggle GPU preflight evidence |
|---|---|---|
| Core CUDA runtime | `torch`, `torchvision`, `torchsde` | `torch 2.11.0+cu130` confirmed; torchvision and torchsde were not reported |
| Model / numerical stack | `numpy`, `einops`, `transformers>=4.50.3`, `tokenizers`, `sentencepiece`, `safetensors>=0.4.2`, `scipy`, `Pillow>=10.1.0` | Transformers 5.20.2 and Safetensors 0.8.0 confirmed; remaining packages not reported |
| Web / configuration | `aiohttp>=3.11.8`, `yarl>=1.18.0`, `pyyaml`, `requests`, `simpleeval>=1.0.0` | Not reported |
| ComfyUI-specific | `comfyui-frontend-package==1.61.17`, `comfyui-workflow-templates==0.11.134`, `comfyui-embedded-docs==0.5.19`, `comfy-aimdo==0.6.2`, `comfy-kitchen==0.2.43` | Not reported |
| Video / database / utilities | `av>=17.1.0`, `alembic`, `SQLAlchemy>=2.0.0`, `filelock`, `tqdm`, `psutil`, `blake3` | psutil 5.9.5 confirmed; remaining packages not reported |

Optional upstream requirements include `kornia`, `spandrel`, `pydantic`, `pydantic-settings`, `PyOpenGL`, and `comfy-angle`. The native Wan graph does not declare a custom-node dependency, but ComfyUI's own core runtime dependencies still apply.

**Important:** “not reported” means unknown, not absent. The earlier GPU preflight deliberately queried only a short package list. Therefore it cannot support a reliable missing-package count or install-size estimate.

### Safe installation constraints

1. Do not run an unrestricted `pip install -r requirements.txt` until the current CUDA Torch and matching TorchVision versions have been inventoried. The pinned requirements list includes unpinned `torch` and `torchvision`; we must preserve the known-working CUDA build rather than accidentally replacing it with a CPU or incompatible wheel.
2. Before any install, inventory installed distributions and their metadata sizes, check the exact Python 3.13 wheel availability for ComfyUI-specific packages, and measure free space. This inventory must not download packages or model weights.
3. If any required dependency lacks a compatible prebuilt wheel, stop and reassess; do not trigger a long source build on Kaggle.
4. Keep pip's cache outside the model/output working area or disable caching for the eventual bounded install. Avoid retaining duplicate downloaded wheels and unpacked copies.
5. Only after this audit should we calculate a conservative install allowance and decide whether the 9.83 GB model set fits with a scratch/output reserve.

### Current decision

The official native Wan workflow and its Studio API bindings pass repository CI static validation. The exact ComfyUI requirements are now known, but the Kaggle package inventory is incomplete and dependency disk usage is unmeasured. **Model download and ComfyUI installation remain blocked.** No model files have been downloaded and no video inference has run.

## Targeted GPU dependency inventory notebook (2026-12-11)

The existing successful no-download GPU preflight notebook has been extended at `notebooks/kaggle_video_gpu_preflight.ipynb`. It now inventories every required distribution in the pinned ComfyUI requirements file plus the optional dependencies, records installed versions, and measures installed package file sizes from distribution metadata. It also reports working and temporary disk availability.

The existing workflow `.github/workflows/kaggle-video-gpu-preflight.yml` already submits this notebook to a private Kaggle GPU kernel with internet disabled. Reusing this short preflight is preferable to repeating the cancelled Wan compatibility notebook. The notebook performs no pip install, package download, model download, model load, or generation. Its size measurements may count shared files more than once and are a conservative inventory, not a resolver prediction.

The updated notebook commit is `a9682ad054fb1a40078c929f0d96f694e36c2583`. GitHub Actions tests for this commit are being checked separately. This inventory must still be executed on Kaggle before any installation or model download decision.


## Actual Kaggle dependency inventory results (2026-12-11)

The updated inventory was successfully executed on Kaggle in 8.62 seconds (workflow run `48881170114`; artifact `kaggle-video-gpu-preflight`). It confirms the earlier GPU/runtime baseline and now provides package-level measurements:

- Python 3.13.16; PyTorch `2.11.0+cu130`; CUDA 13.0; two Tesla T4 GPUs, each 15,360 MiB.
- Available system RAM at inspection: approximately 29.8 GiB.
- Free `/kaggle/working`: 20.94 GB decimal (about 19.5 GiB).
- Required packages confirmed installed include Torch, TorchVision `0.26.0+cu130`, NumPy, einops, Transformers, tokenizers, SentencePiece, Safetensors, aiohttp, yarl, PyYAML, Pillow, SciPy, tqdm, psutil, Alembic, SQLAlchemy, filelock, requests and blake3.
- Required distributions not installed: `torchsde`, `av`, `comfy-aimdo`, `comfy-kitchen`, `simpleeval`, `comfyui-frontend-package`, `comfyui-workflow-templates`, and `comfyui-embedded-docs`.
- Optional packages already present include kornia, pydantic, pydantic-settings and PyOpenGL. Optional spandrel and comfy-angle are not installed.

The measured Torch distribution alone occupies about 1.14 GB of package files in the existing environment. Do not reinstall or replace the working CUDA-enabled Torch/TorchVision pair. The report measures installed distribution files, not the size of future wheels or their dependency closure; shared files may be counted more than once.

### Updated decision

This inventory is a successful, fast diagnostic—not an installation test. Eight required distributions remain absent. The next safe task is to check exact Python 3.13 wheel availability and dependency constraints for those packages, while explicitly excluding Torch and TorchVision from any resolver changes. Then estimate the additional installed footprint and temporary download/cache needs. Keep the 9.83 GB Wan model download blocked until that calculation leaves a substantial scratch/output reserve on the 20.94 GB working volume. No packages or model weights were installed or downloaded by this inventory; no video inference occurred.


## Preliminary Python 3.13 wheel availability review (2026-12-11)

A public PyPI metadata review was performed for the missing dependency set. It is encouraging but is **not** a substitute for resolving the exact pinned requirements against this Kaggle environment:

- `comfy-aimdo 0.6.2` publishes a Linux x86-64 manylinux CPython stable-ABI wheel and a universal wheel.
- `comfy-kitchen 0.2.43` publishes a universal wheel and a Linux x86-64 manylinux stable-ABI wheel. The native wheel is materially larger (about 90 MB); the universal wheel is about 380 kB. Do not force the smaller wheel until its backend behavior is checked.
- `av 17.1.0` publishes a Linux x86-64 manylinux CPython stable-ABI wheel (about 35 MB), compatible in principle with newer CPython versions using the stable ABI.
- The pinned frontend package `comfyui-frontend-package 1.61.17` publishes a universal wheel (about 34.2 MB).
- `torchsde` and `simpleeval` publish universal Python wheels.
- The workflow-template and embedded-docs packages also publish universal wheels in the inspected releases; exact versions must match the pinned ComfyUI requirements.

These results indicate that several missing packages need not trigger source builds. They do not yet prove that the complete dependency closure resolves without changing Torch/TorchVision. The native Comfy Kitchen wheel, the exact pinned versions, and any transitive requirements still need to be accounted for.

### Next safe action

Use a bounded package-resolution dry run against the exact pinned ComfyUI revision, with Torch and TorchVision explicitly protected and no package installation. Capture the resolver report and wheel sizes, then calculate the total with a scratch/cache reserve. Do not download model weights or run inference during this step. The 9.83 GB Wan download remains blocked pending that result.

Public package metadata reviewed:
- https://pypi.org/project/comfy-aimdo/0.6.2/
- https://pypi.org/project/comfy-kitchen/0.2.43/
- https://pypi.org/project/av/17.1.0/
- https://pypi.org/project/comfyui-frontend-package/1.61.17/
- https://pypi.org/project/torchsde/0.2.6/
- https://pypi.org/project/simpleeval/1.0.8/


## Protected dependency-resolution dry run (2026-12-11)

A separate Kaggle notebook and manual workflow have been added:
- Notebook: `notebooks/kaggle_comfyui_dependency_dryrun.ipynb`
- Workflow: `.github/workflows/kaggle-comfyui-dependency-dryrun.yml`
- Kaggle kernel: `ai-video-studio-comfyui-dependency-dryrun`

The notebook fetches the pinned ComfyUI requirements file and runs pip's `--dry-run --report` resolver with `--only-binary=:all:` and `--no-cache-dir`. It freezes the versions observed in the preceding Kaggle inventory, including `torch==2.11.0+cu130` and `torchvision==0.26.0+cu130`. It does not install packages or model files and does not load or generate media. It allows internet access only for package metadata/wheel resolution and checks candidate wheel sizes with HTTP HEAD requests. The resolver is capped at 300 seconds; the workflow polls Kaggle for up to six minutes.

The report lists every planned package/version and available wheel byte size, flags any protected package appearing in the install plan, records resolver errors, and applies a conservative peak-space planning allowance of three times the candidate wheel-download size plus the 9.83 GB model set, 150 MB source allowance, and a 3 GB scratch/output reserve. This is a planning estimate, not a measured installed footprint. If the resolver cannot complete with binary wheels while preserving the pinned environment, do not install anything.

**Current status:** code and workflow are committed, but the Kaggle dry run has not yet been executed. No packages or Wan model weights have been installed or downloaded. The next step is to run the new workflow manually from GitHub Actions, then retrieve and inspect its artifact.
