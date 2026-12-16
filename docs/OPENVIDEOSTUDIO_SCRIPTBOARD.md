# OpenVideoStudio Script + Storyboard Engine

The preferred short-form script/storyboard engine is a pinned integration of
[OpenVideoStudio](https://github.com/mne03005-png/OpenVideoStudio), licensed
under Apache-2.0. The Studio calls its existing Ollama-backed script and
storyboard stages rather than recreating those stages from scratch.

## What the integration does

1. Sends the premise, genre, duration, visual style, aspect ratio and language
   to OpenVideoStudio's script stage.
2. Generates a scene-by-scene script.
3. Generates one canonical recurring-character identity and one environment
   identity for the project.
4. Produces a storyboard entry for each scene, including image prompts,
   motion prompts, camera size/movement, mood, continuity notes, narration
   text and subtitle text.
5. Converts the upstream output into the Studio's versioned project, script,
   scene, shot, character, location and voice-profile records.
6. Validates every normalized record against the Studio's JSON Schemas before
   reporting PASS or creating the import ZIP.

The adapter lives at `engines/openvideostudio_adapter.py`. Unit tests cover
schema conversion, narration preservation, aspect-ratio prompt handling and
scene-number mismatches.

The earlier ChangJi pilot is retained only for reference and is marked deprecated. Its source prompts and story schema are Chinese-oriented, so it is not the preferred engine for English-language production.

## Current acceptance-test boundary

- The first Kaggle acceptance pilot is deliberately limited to **15–60
  seconds**. The upstream project reports independently verified 30- and
  60-second end-to-end runs on an RTX 3060 Laptop GPU. Only **9:16** was used
  in those acceptance runs; 16:9 and 1:1 are implemented upstream but have
  not been separately validated. Longer durations will be enabled only after
  their own acceptance checks.
- The pilot uses Qwen3 8B through Ollama on a Kaggle GPU. Script and storyboard
  generation use local inference; no paid LLM API key is required.
- The integration stops after script/storyboard generation and Studio-schema
  validation. It does **not** generate images, video clips, speech, music or
  sound effects in this pilot.
- The upstream engine creates narration text, not a dialogue-heavy feature
  screenplay. Character-specific voice profiles are placeholders awaiting
  human voice selection; they are not evidence that voice matching or TTS has
  run.
- The upstream project documents Linux as expected but not end-to-end
  verified. This integration therefore exercises only the Python
  script/storyboard stages in Kaggle, not its full Windows-oriented render
  pipeline.
- Model weights have separate terms from the Apache-2.0 software license.
  Review the Qwen model's current license before commercial distribution.

## Run the pilot

The workflow is manual-only. Editing or committing code does not start a GPU
job.

1. Open [Kaggle OpenVideoStudio Scriptboard Pilot](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/workflows/kaggle-openvideostudio-scriptboard.yml).
2. Select **Run workflow**.
3. Enter the premise and select duration, aspect ratio, style and language.
4. Wait for the workflow to finish. It retrieves the Kaggle logs and output
   automatically and attaches an artifact named
   `openvideostudio-scriptboard-pilot`.

Before it submits to Kaggle, the workflow runs the adapter's Python syntax
check and unit tests, then clones the pinned upstream source and verifies that
its Ollama, script and storyboard modules import successfully. If any of
these checks fail, no Kaggle GPU job is submitted.

The artifact contains the raw upstream script/storyboard, normalized Studio
records, schema-validation report and an import ZIP. A PASS means the
structured planning records were generated and validated; it does not mean
that media rendering or final-video quality has been tested.

## Pinned upstream source

- Repository: https://github.com/mne03005-png/OpenVideoStudio
- Pinned source commit: `175da9960411fbe740932b0a08d57e32a4a36a18`
- License: Apache-2.0
- Upstream model default: `qwen3:8b`


## Duration acceptance semantics

A generated storyboard can pass schema validation while still missing the requested
runtime. The report therefore separates structural validity from production acceptance:
`schema_result=PASS` means the Studio records are valid; `duration_acceptance=FAIL`
and `production_readiness=REVIEW_REQUIRED` mean the storyboard must be shortened
or otherwise revised before production. The workflow preserves and uploads valid
planning artifacts with a warning instead of hiding useful output behind a failed CI
run. A clean duration result requires the planned shot total to be within 20% of the
requested duration.
