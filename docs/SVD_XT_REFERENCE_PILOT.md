# SVD XT reference-conditioned video pilot

This guide covers the Kaggle workflow that tests Stable Video Diffusion XT image-to-video generation and imports a verified clip into the Studio. It is a bounded pilot, not a permanent GPU service.

## Workflow and credentials

Run the manually triggered workflow:

`https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/workflows/kaggle-svd-xt-reference-pilot.yml`

It uses four GitHub Actions repository secrets:

- `KAGGLE_USERNAME` — Kaggle account username.
- `KAGGLE_KEY` — legacy Kaggle API key from the account's `kaggle.json`.
- `KAGGLE_API_TOKEN` — separate Kaggle API token generated in Kaggle account settings.
- `HF_TOKEN` — Hugging Face read token with access to the gated SVD XT model.

Never put token values in source files, notebook output, issue comments or chat messages. The workflow transfers the Hugging Face token into a private Kaggle dataset for API-submitted notebook execution. The dataset must remain private. Do not publish it or attach it to a public notebook.

The notebook requires access approval for `stabilityai/stable-video-diffusion-img2vid-xt-1-1`. Accept the model conditions on Hugging Face using the account that owns the token before starting a run.

## Start and monitor a run

1. Open the workflow link above.
2. Tap **Run workflow** and start one run only.
3. Wait for the Kaggle kernel to reach a terminal state. Do not start a duplicate while it is queued or running.
4. A completed GitHub workflow should upload the evidence artifact named `svd-xt-reference-conditioned-pilot`.
5. Download the artifact ZIP from that run's **Artifacts** section. It contains the pilot log, report JSON and output bundle when those files were recovered.

A successful GitHub submission is not proof of successful inference. The report must say `inference_completed_visual_review_required`, and the bundle must contain the MP4 whose SHA-256 and byte count match the report. GPU out-of-memory, dependency errors and other notebook failures must be diagnosed from the recovered log/report before retrying.

## Import the recovered clip

The Studio dashboard includes **Import a completed Kaggle SVD XT clip** in the unified generation workspace.

1. Open the Studio dashboard's **Import a completed Kaggle SVD XT clip** section.
2. Enter the target scene ID and shot ID.
3. Select the complete GitHub Actions evidence ZIP from Run #14 (or a later successful run), then tap **Upload, verify and import evidence ZIP**. The dashboard accepts evidence ZIPs up to 8 MB.
4. The server extracts only the required report and video bundle into `build/recovered/`, verifies them, and imports the clip. No manual extraction or project-relative file paths are needed.

The older **Verify and import SVD XT clip** path remains available if the report and inner bundle have already been placed inside the Studio project folder.

The importer rejects failed reports, wrong model IDs, unsafe ZIP paths, symbolic links, encrypted entries, invalid dimensions/frame rates, oversized videos, mismatched byte counts, incorrect SHA-256 digests and non-MP4 files. It also refuses to overwrite an existing shot file.

A successful import creates:

- `build/scene-to-shot/<project_id>/svd-xt/<shot_id>.mp4`
- `build/scene-to-shot/<project_id>/video_manifest_svd_xt.json`

The manifest registers the clip using the Studio shot-video-generation structure. Import status is **imported for review**, not publish-ready.

## Multi-shot end-to-end test

The five-shot pilot plan, reference-image requirements, execution gates and acceptance checklist are documented in [SVD XT Five-Shot End-to-End Test](SVD_XT_FIVE_SHOT_END_TO_END_TEST.md). Complete the live dashboard import and review of the existing Run #14 clip before spending additional Kaggle GPU time.

## Required checks before assembly

1. Run the Studio video technical QC against the imported MP4 and confirm full decode, dimensions, frame rate and duration.
2. Watch the entire clip and inspect representative frames against the reference image.
3. Review subject integrity, motion, temporal stability, framing and visual defects using the [production-quality acceptance standard](PRODUCTION_QUALITY_ACCEPTANCE_STANDARD.md).
4. Only after the clip passes human review should it be used in scene-to-shot assembly.

The pilot does not automatically create dialogue, music or sound effects. The existing Studio audio pipeline remains a separate stage. Kaggle free GPU access is quota-limited and is not guaranteed. Do not silently switch to paid compute.
