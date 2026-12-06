# Sampled-Frame Video Understanding

This optional local stage extracts evenly spaced frames from generated clips with FFmpeg, then compares each sampled frame with approved character/environment/prop reference images using the existing local OpenCLIP image-embedding adapter.

## Input

```json
{
  "clips": [
    {
      "asset_id": "shot-001",
      "video_path": "renders/shot-001.mp4",
      "expected_subjects": [
        {
          "subject_id": "hero",
          "category": "character",
          "reference_paths": ["references/hero-front.png", "references/hero-side.png"]
        },
        {
          "subject_id": "kitchen",
          "category": "environment",
          "reference_paths": ["references/kitchen-master.png"]
        }
      ]
    }
  ]
}
```

## Run

Install FFmpeg/FFprobe and the same explicitly selected local OpenCLIP/PyTorch/Pillow environment and checkpoint described in [Semantic Visual Consistency](SEMANTIC_VISUAL_CONSISTENCY.md).

```bash
python -m quality.video_understanding video_understanding.json \
  --base-dir . --model ViT-B-32 \
  --checkpoint /path/to/local/openclip-state-dict.pt \
  --device cpu --samples 5 --threshold 0.72 \
  --output build/video_understanding_report.json
```

The report's `results` list is compatible with the optional semantic-report input of `quality.review`; use it with the original video manifest and technical video QC report to combine results into the human-gated review queue.

## What it does and does not establish

- Extracts a configurable number of evenly spaced frames and records timestamps.
- Compares every sampled frame with approved references for each explicitly declared expected subject.
- Flags below-threshold comparisons for human review.
- Does not verify identity, exact clothing, props, facial expressions, motion, flicker, lip-sync, camera continuity, or events between sampled frames.
- A passing similarity score is not proof that a character remained consistent throughout the clip. Calibrate thresholds on representative footage and retain human approval.
- No model weights are bundled or downloaded; no actual model inference has been run as part of this repository change.
