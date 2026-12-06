# Shot-level correction briefs

Generate a targeted correction plan from the visual review queue:

```bash
python -m quality.shot_correction build/visual_review_package.json \
  --sequence-report build/sequence_continuity_report.json \
  --output build/shot_correction_plan.json
```

Each brief links the affected asset and shot to the original positive/negative
prompts and preserves the original canvas, seed, reference asset IDs, reference
image, reference strength, LoRA and consistency profile settings. Suggested
actions are scoped to reported issues such as missing/extra entities, duplicate
detections, unmapped detections, and flagged face/hairstyle/wardrobe/prop/
environment regions.

The tool deliberately does not rewrite the prompt or execute generation.
A missing frame sample is treated as an analysis-input problem, not proof of a
bad image. A reviewer must inspect the original media, approve the diagnosis,
write a revised prompt and use the separately gated regeneration workflow.
