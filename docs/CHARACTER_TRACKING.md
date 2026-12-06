# Character Detection and Tracking Foundation

This stage associates bounding-box detections across sampled frames and audits explicit character labels. It uses intersection-over-union (IoU) to maintain short-term track IDs when boxes overlap sufficiently.

## Input contract

The input is a JSON manifest containing frames in timestamp order (the engine sorts them). A detector/recognizer adapter can supply the detections. Each detection requires a bounding box `[x1, y1, x2, y2]`; `confidence` and `subject_id` are optional.

```json
{
  "clips": [
    {
      "asset_id": "shot-001",
      "expected_subjects": ["character-hero", "character-guard"],
      "frames": [
        {
          "timestamp_seconds": 0.0,
          "detections": [
            {"bbox": [120, 60, 340, 520], "confidence": 0.94, "subject_id": "character-hero"}
          ]
        },
        {
          "timestamp_seconds": 0.5,
          "detections": [
            {"bbox": [128, 62, 348, 522], "confidence": 0.92, "subject_id": "character-hero"}
          ]
        }
      ]
    }
  ]
}
```

Run:

```bash
python -m quality.character_tracking character_detections.json \
  --iou-threshold 0.3 --max-gap-frames 1 \
  --output build/character_tracking_report.json
```

## What it checks

- Assigns stable short-term `track_id` values to overlapping detections.
- Retains explicitly supplied `subject_id` labels across matched detections.
- Flags duplicate detections carrying the same subject label in one frame.
- Flags expected subjects that were never detected in the supplied sequence.
- Records timestamps, bounding boxes, confidence and track observations.

## Critical boundary

IoU is geometric box association, not face recognition. This module does **not** decide that an unlabelled person is a particular character. A real local detector/recognizer must produce detections and, if identity is required, verified `subject_id` labels. The output marks `identity_recognition_performed: false` so downstream stages cannot mistake track IDs for character identities.

Tracks can fragment during camera cuts, occlusion, rapid movement or large changes in framing. This first version is a deterministic association and audit layer; face embeddings, person re-identification, pose tracking, segmentation, wardrobe recognition and cross-shot identity matching remain future adapters. Human review is required.
