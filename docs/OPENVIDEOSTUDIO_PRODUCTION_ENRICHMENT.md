# OpenVideoStudio production enrichment

The OpenVideoStudio import now passes its normalized storyboard through a production-enrichment stage before saving the review package.

## 1. Character and environment continuity

For every shot, the importer reads its character IDs and location ID from the continuity record. It appends the corresponding character/environment reference prompts and locked attributes to both image and video prompts, and carries forward any known reference asset IDs. Missing identity references are reported rather than invented.

This is a prompt/reference handoff, not proof of visual consistency. Generated frames still need comparison and human review.

## 2. Stable voice assignment and narration handoff

Voice assignments are keyed by character and retain the same approved voice ID/profile settings across scenes. The importer does not infer which character is speaking a narration line. A shot must explicitly reference a voice profile.

Unapproved or placeholder profiles remain blocked for synthesis. If a narration shot explicitly references an approved profile with a stable voice ID, the importer creates a queued request compatible with the Studio's local Piper synthesis workflow. The import itself does not execute Piper or generate WAV files.

To synthesize, review and approve the profile, ensure its local Piper model path and executable are available, then use the existing voice synthesis workflow. Audition output before accepting it.

## 3. Music and sound-effect matching

The importer calls the existing local sound-design matcher. It infers scene mood, derives common sound-effect/ambience cues from shot action and explicit sound notes, and creates time-aligned events. Only local catalog assets marked license_status=verified can be selected.

When no verified local audio catalog is available, cues remain unmatched with warnings. The importer never invents audio files, downloads assets, or claims that music/SFX have been generated. Review license and attribution before commercial use.

## 4. Image/video job preparation

Every shot receives a prepared image job and video job with aspect-ratio dimensions, frame count, FPS, prompts, continuity-lock state, and reference asset IDs. Both jobs remain planned_not_submitted and require human review. No model inference is started by importing the storyboard.

## Output and status boundary

The package now includes enriched shots.json, generation_jobs.json, voice_assignments.json, dialogue_requests.json, audio_plan.json, and a detailed continuity_report.json.

The following remain distinct:
- planning and job preparation: performed during import;
- local asset matching: performed only against a verified local catalog;
- voice synthesis, music/SFX generation, image generation, and video generation: not performed during import;
- visual/audio acceptance: requires human review and actual generated media.

Run the Python test workflow to validate the integration. CI tests do not substitute for a real Piper audition or a GPU image/video inference run.