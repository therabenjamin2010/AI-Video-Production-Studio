# Consistency profiles

A consistency profile stores approved visual constraints for one character or environment. Profiles are passed in the visual-reference plan under `consistency_profiles`; each asset selects one using `consistency_profile_id`.

Supported locks:

- `identity_lock`: stable facial and physical traits explicitly approved by the creator.
- `wardrobe_lock`: garments, colors and accessories that must remain stable.
- `environment_lock`: layout, architecture, set dressing and lighting constraints.
- `style_lock`: visual language such as lens character, rendering approach and palette.
- `negative_constraints`: unwanted changes appended to the negative prompt.
- Optional reference image, reference asset IDs and LoRA settings.

The runner checks that the profile belongs to the same subject as the asset, applies the lock text to positive/negative prompts, and carries its reference/LoRA settings into the generation request. A missing profile or mismatched subject is an error, not silently ignored.

Example:

```json
{
  "project_id": "film-01",
  "consistency_profiles": [{
    "profile_id": "mara-v1",
    "subject_id": "mara",
    "identity_lock": ["same oval face", "same dark brown eyes", "short black curls"],
    "wardrobe_lock": ["dark green coat", "silver pendant"],
    "negative_constraints": ["different face", "new clothing"],
    "reference_asset_ids": ["ref-character-mara"],
    "reference_image_filename": "mara-approved.png",
    "reference_strength": 0.45
  }],
  "assets": [{
    "asset_id": "mara-closeup-01",
    "subject_type": "character",
    "subject_id": "mara",
    "prompt": "cinematic close-up, looking out of frame",
    "consistency_profile_id": "mara-v1"
  }]
}
```

See `schemas/consistency-profile.schema.json` for the data contract. This is prompt and asset conditioning, not automatic visual recognition. Face/wardrobe similarity scoring and IP-Adapter custom-node workflows are separate future integrations.
