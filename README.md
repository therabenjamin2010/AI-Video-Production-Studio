# AI-Video-Production-Studio
Open-source, agentic AI filmmaking and automated movie production platform.


## Initial data foundation

The first versioned JSON Schema contracts are now in `schemas/`:

- `project.schema.json` — project brief and production settings.
- `script.schema.json` — screenplay versions and scene references.
- `scene.schema.json` — scene breakdown, dialogue, location, and continuity.
- `shot.schema.json` — shot planning, camera intent, sound, and generation prompts.
- `asset.schema.json` — media metadata and provenance/licensing.
- `generation-job.schema.json` — resumable jobs and compute estimates.

See [Schema Guide](docs/SCHEMA_GUIDE.md) and [sample project](examples/sample-project.json). These are data contracts; automated validation and production execution are not implemented yet.
