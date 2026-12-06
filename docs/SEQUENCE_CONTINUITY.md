# Sequence-level character and prop continuity

The sequence continuity audit checks mapped character/prop presence across the ordered shot plan and joins optional region appearance results (face, hairstyle, wardrobe, prop, environment).

## Input

Create `build/sequence_continuity_input.json`:

```json
{
  "expected_plan": {
    "shots": [
      {"shot_id": "shot-001", "expected_entities": [{"entity_id": "character-ada"}, {"entity_id": "prop-key"}]},
      {"shot_id": "shot-002", "expected_entities": [{"entity_id": "character-ada"}]}
    ]
  },
  "clips": [
    {"shot_id": "shot-001", "frames": [
      {"timestamp_seconds": 0.0, "detections": [
        {"entity_id": "character-ada", "track_id": "track-1"},
        {"entity_id": "prop-key", "track_id": "track-2"}
      ]}
    ]}
  ],
  "region_report": {"results": []}
}
```

Populate `entity_id` only after a human-reviewed identity/prop mapping. Unassigned detections are explicitly flagged.

## Run

```bash
python -m quality.sequence_continuity build/sequence_continuity_input.json \
  --output build/sequence_continuity_report.json
```

A shot is sent to review when expected entities are absent, unexpected or duplicate entities appear, detections remain unmapped, frames are missing, or an enabled region check is not passing. Shot-to-shot presence changes are reported as observations rather than automatic failures because intentional camera cuts and off-screen action are normal.

This is a deterministic metadata audit, not an identity-recognition model. Region similarity is supplied by the separate configured region-feature provider. No weights or detector are bundled, and no automatic identity assignment occurs. Human approval remains mandatory.
