# Semantic Visual Consistency

This optional stage compares generated stills with approved reference images using local image embeddings.

## Input format

Create a JSON file with approved references and candidate images. Categories should be consistent, for example `character`, `environment`, `prop`, or `style`.

```json
{
  "references": [
    {"asset_id":"hero-reference","subject_id":"hero","category":"character","path":"assets/hero-reference.png"}
  ],
  "candidates": [
    {"asset_id":"shot-001","subject_id":"hero","category":"character","path":"renders/shot-001.png"}
  ]
}
```

## Run

Install a compatible local PyTorch, Pillow and OpenCLIP environment, and obtain model weights explicitly:

```bash
python -m pip install pillow open_clip_torch
python -m quality.semantic_consistency visual_comparison.json \
  --model ViT-B-32 --pretrained YOUR_LOCAL_OR_APPROVED_PRETRAINED_TAG \
  --device cpu --threshold 0.72 \
  --output build/semantic_visual_report.json
```

Use a supported model/pretrained combination for your installed OpenCLIP version. Model code and each selected weight file have their own licensing and hardware requirements; review those terms and obtain weights separately. This repository does not bundle weights or silently download them.

## How to interpret

- `pass`: similarity met the configured threshold.
- `review`: similarity fell below the threshold.
- `not_compared`: candidate or approved reference is missing.

The default threshold is a starting point only. Calibrate it on representative images from the chosen model, visual style, crop and generation workflow before using it as a production gate.

## Critical limitations

Embedding similarity is a broad visual-feature signal. It is not face recognition, proof of character identity, wardrobe verification, prop detection, or a guarantee that a scene matches the script. For character identity, use a separately reviewed and appropriately licensed face/identity method with consent and privacy safeguards. Separate crops or references may be needed for wardrobe, props and environments. Human approval remains mandatory.
