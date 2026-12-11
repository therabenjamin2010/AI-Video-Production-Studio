# Video model selection: low-bandwidth Kaggle pilot

Status: candidate selected for a controlled pilot; no model weights downloaded and no video inference run.

## Decision

Use **Wan2.1 T2V 1.3B at 480p** as the first candidate for a real video-generation smoke test on a Kaggle Tesla T4. This is a candidate, not a confirmed compatible runtime.

Reasons:
- The official model card reports 8.19 GB VRAM for the 1.3B model and recommends 480p; it reports a five-second 480p generation time of about four minutes on an RTX 4090, not on a T4.
- The model card and upstream repository identify Apache-2.0 licensing.
- The 14B Wan variants are not appropriate for this first constrained test.

Official references:
- https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B
- https://github.com/Wan-Video/Wan2.1
- https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged

## Download budget warning

The original Hugging Face repository reports approximately 17.6 GB total. Its listed files include a 5.68 GB diffusion checkpoint, an 11.4 GB T5 text encoder and a 508 MB VAE.

The Comfy-Org ComfyUI repackaging offers a smaller precision-specific set. Published listings indicate approximately:
- 2.84 GB Wan 1.3B FP16 diffusion model
- 6.7 GB FP8 T5 text encoder
- 0.3 GB VAE

Estimated total for that set: roughly 9.8 GB, before workflow files, Python packages, caches and any retry overhead. Treat this as an estimate to verify against the exact files before downloading. It is still a substantial data transfer and must not be started silently.

## Alternatives considered

- LTX-Video 2B distilled FP8: the main weight file alone is listed at 4.46 GB, but the v0.9.x project is now marked legacy and its model licence is not the straightforward Apache-2.0 grant shown for Wan. Do not select it without a separate licence review and dependency-size estimate.
- CogVideoX-2B: Diffusers documentation reports 12.5 GB VRAM for FP16 inference or 7.8 GB with INT8 quantization. The FP16 figure leaves little headroom on a T4, and the quantized route adds dependency and compatibility risk. Its commercial-use licence also needs a separate check before selection.

## Pilot constraints

1. Do not download model weights during inventory or preparation.
2. Do not download MOSS-SoundEffect, ACE-Step, or other audio models for this video pilot.
3. Do not install a full ComfyUI stack until the chosen workflow and exact file list are fixed.
4. Prefer a single short 480p test, with prompt extension disabled and memory-saving/offload options where supported.
5. Capture GPU type, free VRAM, peak VRAM, elapsed time, download bytes, output file size, FFprobe metadata and a visual review.
6. Mark video generation as operational only after an actual model-specific workflow completes and produces a valid playable clip.
7. If the Kaggle session is not assigned a T4 or cannot provide sufficient RAM/disk/time, stop before downloading weights.

## Current readiness

- Kaggle inventory notebook completed successfully in CPU-only diagnostic mode.
- The inventory intentionally disabled GPU; it does not establish whether a new Kaggle session will receive a T4.
- No ComfyUI server, video checkpoint or model-specific workflow was present in that inventory.
- Existing Stable Diffusion image pilot success is not evidence that video generation works.

Next action: create a no-download, GPU-enabled preflight that checks the actual assigned Kaggle GPU, RAM, free disk, Python/CUDA/PyTorch versions and runtime limits. Only after that preflight passes should the notebook offer the explicit Wan model download and video smoke-test stage.
