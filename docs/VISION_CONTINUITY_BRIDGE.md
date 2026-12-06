# Detection-to-film continuity bridge

This bridge connects three explicit steps: a local detector report, a named
human review mapping detections to screenplay entity IDs, and the ordered
film-level continuity audit.

## Workflow

1. Create an expected shot plan with `shot_id`, `sequence` and
   `expected_entities` (including any known wardrobe, hairstyle, prop and
   context metadata).
2. Run `quality.local_vision` on keyframes.
3. Apply `apply_human_identity_review` to map detections to stable screenplay
   entity IDs. The detector itself never assigns character identity.
4. Call `build_film_continuity_input` to join the reviewed observations to the
   expected shot plan.
5. Run `quality.film_continuity.audit_film_continuity` or write the bridge
   output to JSON and use the existing CLI.

Example:

```python
from quality.local_vision import apply_human_identity_review
from quality.vision_continuity_bridge import build_film_continuity_input
from quality.film_continuity import audit_film_continuity

reviewed = apply_human_identity_review(detection_report, review_document)
audit_input = build_film_continuity_input(
    expected_shot_plan, reviewed,
    asset_to_shot={"keyframe-001": "shot-001"}
)
report = audit_film_continuity(audit_input)
```

By default, a keyframe `asset_id` must equal its `shot_id`. Supply
`asset_to_shot` when they differ. Every expected shot remains in the output,
even if it has no matching detection result, so missing observations cannot
silently disappear. Unassigned detections are counted and cause a review issue;
they are never guessed to be a screenplay entity.

This bridge does not infer clothing, hairstyles, props, locations or identity
from pixels. The film audit compares the expected metadata with only the
human-approved entity observations supplied here.


If multiple keyframes belong to one shot, map each asset to the same shot ID.
Approved observations for the same entity are merged into one shot-level entity
record while retaining the contributing detection IDs. Repeated detections of
the same approved entity within a single keyframe are collapsed and explicitly
flagged for review; they are not passed through as duplicate entity IDs.


## Command-line bridge

After saving the expected shot plan and human-reviewed identity output as JSON:

```bash
python -m quality.vision_continuity_bridge build/expected_shot_plan.json \
  build/reviewed_identity_report.json \
  --asset-map build/asset_to_shot.json \
  --output build/film_continuity_input.json

python -m quality.film_continuity build/film_continuity_input.json \
  --output build/film_continuity_report.json
```

The optional asset map is a JSON object such as
`{"keyframe-001": "shot-001", "keyframe-002": "shot-001"}`.
Omit it when asset IDs already equal shot IDs.
