# Local vision detector adapter

The studio now has an optional local YOLO adapter for detecting trained object
classes in generated keyframes. It can find categories such as people and
objects when those categories exist in the checkpoint's training labels.

## Requirements

Install the optional `ultralytics` package in the studio environment and supply
a compatible YOLO checkpoint that you have already downloaded. The studio does
not download model weights automatically. A local checkpoint path is mandatory.

## Input manifest

```json
{
  "images": [
    {"asset_id": "shot-001", "image_path": "build/keyframes/shot-001.png"},
    {"asset_id": "shot-002", "image_path": "build/keyframes/shot-002.png"}
  ]
}
```

Run:

```bash
python -m quality.local_vision build/keyframe_detection_input.json \
  --checkpoint models/detector.pt \
  --base-dir . \
  --confidence 0.35 \
  --output build/local_detection_report.json
```

The result includes bounding boxes, class labels and detector confidence.
Detections receive temporary IDs such as `det-0001`. They are intentionally
NOT assigned to screenplay character IDs. A separate human-approved identity
mapping is required before observations can be passed into the film continuity
graph. Generic object detection is not face recognition, character
re-identification, wardrobe analysis or prop ownership detection.

The adapter is lazy-imported: the rest of the studio and its test suite do not
require Ultralytics. It uses only the local checkpoint path supplied by the
operator. No actual model inference is claimed unless this adapter is run with
installed dependencies, a valid checkpoint and real image files.

## Human-approved identity mapping

The detector deliberately leaves character identity blank. A director or
continuity reviewer can map a detection to a stable screenplay entity ID:

```json
{
  "reviewer": "director",
  "assignments": [
    {"asset_id": "shot-001", "detection_id": "det-0001", "entity_id": "character-hero"}
  ]
}
```

Use the Python API after detection:

```python
from quality.local_vision import apply_human_identity_review
reviewed = apply_human_identity_review(detection_report, review_document)
```

The result contains `observed_entities` per asset, with entity IDs only for
detections explicitly approved by the named reviewer. Unassigned detections
remain unassigned. Unknown detection references and duplicate assignments are
rejected. This is an approval workflow, not automated face recognition.
