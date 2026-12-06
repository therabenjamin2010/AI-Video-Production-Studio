# Wardrobe, hairstyle, prop and environment continuity

The region-consistency engine compares feature vectors for explicitly requested regions.
Supported region types: `face`, `hairstyle`, `wardrobe`, `prop`, and `environment`.
It is provider-agnostic and requires a configured local adapter implementing
`analyze_region(image_path, region_type, entity_id)`. The adapter must return an
embedding and may return a bounding box and confidence score.

Approved references are keyed by entity and region type. Candidate records identify
the asset, entity, region type, image path and optional shot ID. This supports a hero's
coat, hair, a named prop, or a location/set reference. Missing expected regions,
low-confidence detections and mismatches require human review.

No detector, segmentation model, checkpoint or weights are bundled, and no weights
are downloaded automatically. The repository does not claim to understand wardrobe
or prop semantics without a configured adapter. Similarity thresholds must be calibrated
for the selected model, image style and region crop strategy.

## Example

```python
from quality.region_consistency import compare_region_consistency

report = compare_region_consistency(
    {"references": approved_region_refs, "candidates": generated_shot_regions},
    provider=local_region_provider,
    base_dir=".",
    threshold=0.72,
)
```

## Unified report

`quality.visual_consistency.build_visual_consistency_report` combines available
technical, semantic, face, region, temporal, video and audio reports per asset.
Every enabled check must have a passing result. Missing results are explicitly sent
to review; failed generation is blocked. The unified module only combines reports:
it does not perform inference itself. Human creative review remains required.
