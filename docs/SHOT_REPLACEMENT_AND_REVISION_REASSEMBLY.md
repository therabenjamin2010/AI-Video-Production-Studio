# Controlled shot replacement and revision reassembly

A correction candidate never overwrites the original shot or original film.

## Workflow

1. Complete final-film review and build a correction handoff.
2. Prepare and execute the selected image/video retry through the existing generation approval flow.
3. Verify completed retry jobs with `verify_final_film_correction_jobs`.
4. Record named human accept/reject decisions with `record_final_film_correction_decisions`.
5. Call `prepare_shot_replacement_revision(root, project_id, revision_id, reviewer, accepted_job_ids)`. Only explicitly accepted, technically valid candidates with unchanged hashes are eligible.
6. Inspect the separate `assembly-revisions/<revision_id>/assembly-plan.json`.
7. Call `prepare_revision_render_approval(...)`, then `render_approved_revision(...)` using the same named reviewer and approval file.

The revision renderer creates its own `final_film.mp4`, optional audio mix/subtitles, and `quality-report.json` inside the revision folder. It rechecks all approved input hashes and consumes the one-use approval before invoking FFmpeg. The original `assembly-plan.json` and `final_film.mp4` are not overwritten.

## Important limitations

- Automatic checks verify files, hashes, streams, dimensions, frame rate, duration, and available audio/subtitle/continuity evidence. They do not establish subjective visual quality, identity consistency, lip-sync, or creative correctness.
- The original final-film review and release gate remain tied to the original film. A revision must undergo its own review and release binding before it can be treated as the final deliverable. Creating/rendering a revision does not publish or release it.
- Rendering requires FFmpeg and any configured local audio/model dependencies on the user's machine. CI uses mocks and does not generate a real film.

## Studio API endpoints

The same flow is exposed by the local Studio server:

- `POST /api/scene-to-shot/revisions/prepare`: `project_id`, `revision_id`, `reviewer`, and `accepted_job_ids`.
- `POST /api/scene-to-shot/revisions/approve`: `project_id`, `revision_id`, `reviewer`, and `approval_id`.
- `POST /api/scene-to-shot/revisions/render`: `project_id`, `revision_id`, `reviewer`, and the returned `approval_file`; optional `ffmpeg` and `ffprobe`.

All three endpoints use the same hash checks and one-use approval rules as the Python functions.
