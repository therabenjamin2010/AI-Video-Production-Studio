# Film-level character and scene continuity

The film continuity graph audits structured expectations and observations across
ordered shots. It checks:
- Expected characters, props and other entities missing from a shot.
- Unexpected observed entities.
- Wardrobe, hairstyle, prop and appearance-state mismatches.
- Location, environment and time-of-day context mismatches.
- Cross-shot changes to entity state when the expected state says it should persist.
- A graph of entity appearances linking consecutive shots.

## Input format

Create a JSON file with a `shots` array. Every shot has a stable `shot_id`,
a numeric `sequence`, and `expected_entities` / `observed_entities` arrays.
Each entity uses a stable `entity_id`. State fields are optional and include
`wardrobe`, `hairstyle`, `props`, `appearance_state`, `location_id`,
`time_of_day` and `environment_id`.

Example:

```json
{
  "observation_source": "local_detector_adapter_v1",
  "shots": [
    {
      "shot_id": "shot-001",
      "sequence": 1,
      "expected_entities": [
        {"entity_id": "hero", "wardrobe": "blue-coat", "props": ["brass-key"], "location_id": "kitchen"}
      ],
      "observed_entities": [
        {"entity_id": "hero", "wardrobe": "blue-coat", "props": ["brass-key"], "location_id": "kitchen"}
      ]
    }
  ]
}
```

Run:

```bash
python -m quality.film_continuity build/film_continuity_input.json \
  --output build/film_continuity_report.json
```

Pass the resulting report into the unified QC report:

```bash
python -m quality.visual_consistency build/keyframe_manifest.json \
  --film-continuity-report build/film_continuity_report.json \
  --technical-report build/visual_qc_report.json \
  --regions-report build/region_consistency_report.json \
  --output build/visual_consistency_report.json
```

The unified report will mark missing or non-passing film-continuity results for
review. The browser workspace already displays enabled checks dynamically, so
`film_continuity` appears in each asset's check list when this report is supplied.

## Important limitations

This is a metadata audit, not visual recognition. The module does not detect
characters, read clothing, recognize props, infer locations or inspect pixels.
Observed entity records must be produced by a separately configured local
detector/vision adapter or entered by a human reviewer. A mismatch or missing
observation triggers review; it is not treated as proof. Human approval remains
required.
