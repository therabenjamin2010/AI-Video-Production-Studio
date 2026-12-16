# OpenVideoStudio handoff into the production pipeline

The OpenVideoStudio pilot exports a normalized bundle at
`openvideostudio_studio_import.json`. The Studio now has a server-side importer
that converts this bundle into the existing scene-to-shot production package.

## What the importer preserves

- Project title, premise, genre, visual style and aspect ratio.
- Ordered scenes and shots, including image and motion prompts.
- Recurring character and environment identity records.
- Per-shot narration and subtitle text.
- Camera movement, mood and transition intent.
- Scene/shot timing and paired image/video generation-job specifications.
- Voice-profile placeholders and per-scene music-selection placeholders.

## Safety boundary

Importing does not generate media or start a job. All image/video jobs are
created as `planned_not_submitted`; the existing generation launcher still
requires each job to be reviewed and approved individually. Narration remains
text until an actual TTS voice is selected and approved. No music or sound
effects are synthesized by the importer.

The importer validates every project, script, scene, shot, character, location
and voice-profile record against the Studio JSON Schemas. It rejects mismatched
project IDs, shots referencing missing scenes, duplicate shot IDs, invalid
durations, unsafe project IDs and accidental overwrites.

## API

The browser dashboard now includes a mobile-friendly JSON file picker. Select the exported `openvideostudio_studio_import.json`, set a project ID and frame rate, then choose **Import OpenVideoStudio bundle**. The project is saved in the same scene-to-shot workspace used by the Studio planner. The dashboard does not yet unpack the ZIP automatically; choose the standalone JSON file from the Kaggle artifact.

The browser dashboard server exposes:

```http
POST /api/openvideostudio/import
Content-Type: application/json
```

The JSON body contains the normalized bundle object under `bundle`, plus the
matching `project_id`. Set `overwrite: true` only when intentionally replacing
an existing project package.

A successful import writes
`build/scene-to-shot/<project_id>/production_package.json` and the related
scene, shot, character, environment, voice, timeline, generation-job and audio
plan files. The result is a review-only package ready for the Studio's existing
scene-generation bridge. It does not bypass the normal model-readiness,
approval, execution or final-film quality gates.

## Current status

The API/import service is implemented and covered by unit tests. A dashboard
file-picker and one-tap artifact download/import experience are not yet
implemented; do not treat the API as a finished mobile import screen.
