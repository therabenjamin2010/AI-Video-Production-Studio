# Visual Review and Controlled Regeneration Queue

This layer combines the technical image report and, when configured, the optional semantic similarity report into one per-asset decision package.

## Run

First generate real local keyframes and inspect them:

```bash
python -m quality.visual_qc build/keyframe_manifest.json --base-dir . --output build/visual_qc_report.json
```

Optionally run the semantic comparison using an explicitly supplied local OpenCLIP checkpoint:

```bash
python -m quality.semantic_consistency visual_comparison.json --checkpoint /path/to/local/checkpoint.pt --output build/semantic_visual_report.json
```

Then combine the reports:

```bash
python -m quality.review build/keyframe_manifest.json build/visual_qc_report.json --semantic-report build/semantic_visual_report.json --max-attempts 2 --output build/visual_review_package.json
```

Omit `--semantic-report` when no embedding model is configured. In that mode, technically inspected images are labelled `technical_pass`, never a full semantic pass.

## Decision states

- `pass`: technical inspection and supplied semantic comparison passed.
- `technical_pass`: technical inspection passed; semantic comparison was not run.
- `review`: warnings, missing checks, or semantic similarity below threshold need human review.
- `failed`: technical QC found an error.
- `blocked`: image generation did not succeed.

## Controlled regeneration

Review and failed assets are listed in `regeneration_queue`. Each entry includes the original generation request, reason codes, previous output, retry count, and remaining retry allowance. The request is preserved so an approved retry can retain its prompt, dimensions, references and consistency conditioning.

The queue is deliberately **not an automatic regeneration trigger**. An operator must approve the retry and invoke the generation adapter. Retry limits are enforced in the report; pass the current attempt counts as JSON, for example:

```json
{"keyframe-shot-01": 1}
```

Use `--max-attempts` to set the cap. The default is two attempts per asset. Generation failures are held for operator investigation rather than blindly retried.

## Important limits

This is a review/decision layer, not an image-recognition guarantee. Embedding similarity is not proof that a character's face, wardrobe, props or environment are correct. Semantic checks depend on a locally installed model and compatible checkpoint. No model weights are downloaded or bundled, and no real inference is implied by mock manifests.
