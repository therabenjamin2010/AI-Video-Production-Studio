# Wan2.1 installation footprint gate

## Dependency resolution result — passed

Kaggle dependency dry-run completed successfully on 2026-12-11.

- ComfyUI source pin: `35415aed11de69d5aee991790e29648e3dabfacd`
- Kaggle Python: 3.13.16
- Resolver exit code: 0
- New wheel downloads in the install plan: 20
- Planned wheel download bytes: 814,332,226 (about 777 MiB)
- Conservative package peak allowance (3× wheel download): 2,442,996,678 bytes
- Existing protected stack unchanged: true
- Protected CUDA/runtime packages in the install plan: none
- No packages installed by the dry-run.
- No model weights downloaded by the dry-run.

## Disk comparison — passed

The same Kaggle run measured 20,940,386,304 bytes free (about 19.50 GiB) in `/kaggle/working`.

Planning allowances:

| Item | Allowance |
|---|---:|
| Wan2.1 T2V 1.3B three-file model set | 9,830,000,000 bytes |
| ComfyUI source | 150,000,000 bytes |
| Conservative package peak | 2,442,996,678 bytes |
| Temporary/output reserve | 3,000,000,000 bytes (about 2.79 GiB) |
| **Estimated peak** | **15,422,996,678 bytes** |

The conservative estimate leaves approximately 5.1 GiB beyond the 3,000,000,000-byte scratch/output reserve. The dry-run gate therefore passes. The next notebook still rechecks free space and exact model file sizes immediately before downloading anything.

## Live schema and inference test

The one-shot GPU notebook `notebooks/kaggle_wan21_t4_video_smoke.ipynb` is configured to:

1. Install the pinned ComfyUI source and resolver-approved dependencies while preserving the existing CUDA PyTorch/TorchVision stack.
2. Start ComfyUI on loopback and query its live `/object_info` endpoint.
3. Validate the actual node inputs and model selectors.
4. Download the three model files only after the disk gate passes.
5. Submit a T4-safe 480×320, 17-frame, 8-step Wan2.1 T2V smoke test.
6. Export the MP4, logs and a JSON report for inspection.

The live schema and video inference results are pending until that notebook finishes. The dry-run passing does not itself prove the workflow or model works.

## References

- Dependency audit run: https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48884600440
- Wan model files and ComfyUI workflow source: https://github.com/Comfy-Org/workflow_templates/blob/main/templates/text_to_video_wan.json
- ComfyUI API workflow format: https://docs.comfy.org/development/api-development/workflow-api-format
- Wan2.1 model usage: https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B
