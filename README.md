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


## First storyboard planner prototype

A dependency-free, deterministic shot-plan scaffold is available in `storyboard/planner.py`. It turns a structured scene JSON file into 1–5 draft shots with duration allocation, camera intent, continuity references, and starter image/video prompts. It does **not** call an AI model or generate images/videos; a director or later AI agent must review the draft.

Run with Python 3.10 or newer:

```bash
python -m storyboard.planner examples/sample-scene.json --output /tmp/sample-shot-plan.json
python -m unittest discover -s tests -v
```

The sample input is `examples/sample-scene.json`. Tests cover ordering, duration totals, required fields, and invalid input handling. A JSON Schema validator and automated schema-to-code checks are still future work.
