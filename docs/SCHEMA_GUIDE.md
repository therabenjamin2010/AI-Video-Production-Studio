# Schema Guide

The JSON schemas in this directory define the first version of the project's interchange format.

## Files

- `project.schema.json`: top-level project manifest and production settings.
- `shot.schema.json`: one planned shot, including camera intent, continuity references, dialogue, sound, and generation prompts.
- `asset.schema.json`: media file metadata and provenance, including source and license status.
- `generation-job.schema.json`: resumable generation/render/QC job, resource estimate, attempts, and error details.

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

Use a JSON Schema Draft 2020-12 validator in automated tests when the runtime is implemented. The sample at `examples/sample-project.json` is a fixture for the project schema. Schema validation in this repository is not yet wired into a test runner.
