# Wan 1.3B / Tesla T4 compatibility preflight

This is a bounded, no-download environment screen. It is deliberately separate from model installation or video generation.

## Latest GPU inventory (2026-12-11)

The successful Kaggle GPU inventory observed two Tesla T4 devices, each with 15,360 MiB VRAM, CUDA 13.0, and PyTorch 2.11.0+cu130. System RAM was approximately 31.3 GiB, with approximately 29.8 GiB available. The Kaggle working volume had approximately 19.5 GiB free. The inventory completed in about 6.9 seconds.

Important: the two GPUs do not combine into one 30 GB VRAM device automatically. A normal single-device Wan workflow must fit on one T4 unless it explicitly implements multi-GPU model parallelism.

## Compatibility preflight

The new notebook checks, without network access or downloads:

- GPU count, model, compute capability and per-device free/total VRAM.
- A tiny FP16 CUDA matrix operation on each visible GPU.
- Available system RAM and free space on /kaggle/working.
- Installed torch/diffusers/transformers/accelerate/safetensors versions.
- A conservative screening gate: each GPU must be a T4 with at least 14 GiB VRAM and pass FP16; at least 20 GiB RAM must be available; at least 16 GiB working disk must be free.

A pass means only that the environment is a plausible candidate for a later controlled setup. It does not demonstrate that Wan weights load, that ComfyUI/custom nodes work, or that a video can be generated.

## Storage caution

The previously estimated Comfy-Org Wan 1.3B component set is about 9.8 GB decimal, before ComfyUI, Python dependencies, caches, temporary files and outputs. The observed 19.5 GiB free working disk is therefore not generous. Do not download the weights until the exact file list and total size are re-verified and sufficient headroom is demonstrated.

No model weights, audio models, ComfyUI or custom nodes are downloaded or installed by this preflight.
