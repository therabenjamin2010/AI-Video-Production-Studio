# Schema Guide

The JSON schemas in this directory define the first version of the project's interchange format.

## Files

- `project.schema.json`: top-level project manifest and production settings.
- `script.schema.json`: versioned screenplay record and scene links.
- `scene.schema.json`: numbered scene, dialogue blocks, and continuity metadata.
- `shot.schema.json`: one planned shot, including camera intent, continuity references, dialogue, sound, and generation prompts.
- `asset.schema.json`: media file metadata and provenance, including source and license status.
- `generation-job.schema.json`: resumable generation/render/QC job, resource estimate, attempts, and error details.
- `character.schema.json`, `location.schema.json`: continuity bible entities.
- `consistency-profile.schema.json`, `continuity-ledger.schema.json`, `continuity-report.schema.json`: continuity settings and reports.
- `visual-reference.schema.json`, `visual-style.schema.json`, `visual-review-package.schema.json`: visual references, style presets, and review packages.
- `voice-profile.schema.json`: approved character voice metadata and provenance.
- `audio-asset-catalog.schema.json`, `audio-qc-manifest.schema.json`: audio asset inventory and quality-control records.
- `integrated-project.schema.json`, `production-workflow.schema.json`: integrated project and workflow manifests.
- `delivery-input.schema.json`: delivery preparation input.
- `face-identity-input.schema.json`, `character-tracking-input.schema.json`: face identity and character tracking inputs.
- `video-generation-job.schema.json`: video-generation-specific job contract.

## Conventions

- Every record carries `schema_version`.
- IDs are stable, lowercase slugs. Do not reuse an ID for a different entity.
- Timestamps use ISO 8601 date-time strings in UTC where possible.
- Asset provenance and license status must be recorded; unknown means unknown, not approved.
- A job describes work to be performed. An asset describes an output or source file.
- Model-specific parameters belong inside adapter-specific input contracts, not in the universal project schema.
- Keep media bytes and model weights outside Git history. Store a URI and SHA-256 checksum in the asset manifest where available.

## First vertical slice

1. Create a project manifest based on `project.schema.json`.
2. Add script and scene records in the next schema increment.
3. Break a scene into ordered shot records using `shot.schema.json`.
4. Link storyboard images and generated media through asset IDs.
5. Track any image/video/audio generation as a `generation-job.schema.json` record.
6. Validate all records before the workflow advances to the next production stage.

## Validation

JSON Schema Draft 2020-12 validation is now wired into GitHub Actions and the unit-test suite. The optional dependency is listed in `requirements-validation.txt`; it is not required by the dashboard or media-generation runtime. Validate all schema documents and the sample project with:\n\n```bash\npython -m pip install -r requirements-validation.txt\npython scripts/validate_record.py --check-schemas\npython scripts/validate_record.py --schema project --file examples/sample-project.json\n```\n\nThe reusable `schema_validation.py` module also exposes `validate_record()` and `validate_file()` for application integration. Current CI discovers and validates every `*.schema.json` document and the sample project; it does not yet automatically validate every project record at every production-stage transition.
