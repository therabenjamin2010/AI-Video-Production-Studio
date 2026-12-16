# OpenVideoStudio worker execution bridge

OpenVideoStudio imports now feed the Studio's existing local generation and Piper workers rather than creating a parallel worker implementation.

## Image and video workers

Use `POST /api/openvideostudio/prepare-workers` with the same validated settings as `POST /api/scene-to-shot/prepare-jobs`: `project_id`, `engines`, `image_model_path`, `video_model_path`, `workflow_template_path`, and optionally `server`, `shot_ids`, `job_id_prefix`, and `negative_prompt`.

The bridge creates one persistent Studio generation job per selected shot and engine. It carries through reference asset IDs, continuity-lock status, character/location IDs, aspect ratio, visual style, and camera metadata. Image and video jobs are saved in `build/generation-jobs/` and remain `awaiting_approval`.

To execute, use the existing endpoints in order:

1. `POST /api/generation/approve` with `job_id`, a real named `reviewer`, and a unique `approval_id`.
2. `POST /api/generation/execute` with that `job_id`.
3. Poll `GET /api/generation/jobs?job_id=...` until the job is `succeeded` or `failed`.

Approval is one-use and bound to the exact job fingerprint. Video jobs additionally require the validated workflow template, installed model and successful pre-generation readiness. No jobs are automatically approved or executed by import or preparation.

## Piper narration worker

`POST /api/openvideostudio/prepare-voice-inputs` with `project_id` exports the imported narration to `piper_scenes.json` and approved character profiles to `approved_voice_cast.json`. Only profiles explicitly marked approved with a stable voice ID and local model path are included. Unapproved lines are reported as blocked.

Then use `POST /api/scene-to-shot/audio/synthesize-dialogue` with:

- `project_id`
- `scenes_file`: returned `piper_scenes.json` path
- `voice_cast_file`: returned `approved_voice_cast.json` path
- `piper_executable`: project-relative local Piper executable path
- `reviewer`: a named reviewer
- `confirmed`: `true`

The existing synthesis worker checks the executable and each local model file before running Piper. It writes a dialogue manifest and refreshed audio timeline. Listen to the results before accepting them.

## Music and sound effects

Use `POST /api/scene-to-shot/audio/prepare` after importing, with a local `catalog_file` whose eligible entries have `license_status` set to `verified`. This matches only existing licensed local assets. If the catalog has no match, events remain unmatched.

To create draft audio from unmatched cues, the existing `/api/scene-to-shot/audio/generate` endpoint supports the `procedural` backend for deterministic WAV drafts, or configured MOSS/ACE-Step services where installed. Procedural audio is not AI inference. Generated audio remains a candidate for listening review.

## Runtime boundary

CI validates the bridges and request construction; it does not prove ComfyUI, model checkpoints, workflow templates, Piper or local audio catalog files exist on a particular runtime. Real generation is available only when those local services and assets are installed and pass their readiness checks.