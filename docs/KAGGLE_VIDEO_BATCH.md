# Kaggle video batch package

The Studio now has a safe export contract for moving approved video jobs to a temporary Kaggle GPU session.

## Export

Run from the Studio project root:

```bash
python -m production.kaggle_video_batch --project-id my-film
```

This creates `build/kaggle-batch/video-batch.zip`. The archive contains:
- `batch_manifest.json` with prompt, negative prompt, dimensions, FPS, duration, seed and job identifiers.
- The exact ComfyUI API workflow template for each job, plus the reference image resolved from the established `build/shot_reference_images` transfer directory when the job stores only its ComfyUI filename.
- Per-job runtime requirements: required ComfyUI node classes and model-selector inputs found in the workflow. The exporter validates Studio adapter binding paths before creating the ZIP.
- The reference image for each job, when its project-local path is recorded in `shot_metadata.reference_local_path` or `reference_asset_path`.

Only jobs with a valid approval file whose fingerprint still matches the job are exported. The workflow template hash is checked again. A job with a reference filename but no localized reference file is rejected rather than silently sent without continuity guidance.

## Important boundaries

- Exporting does not run inference or mark any job successful.
- The package does not contain model weights or custom nodes. The selected model path is a Studio inventory path, not proof that the matching model is present on Kaggle. The requirement list is a preflight manifest, not an installation plan: the Kaggle runner must compare it with live `/object_info`, check model files and selector values, and fail closed when anything is missing or incompatible. The Kaggle runner must separately verify that the selected model and all workflow node classes are installed and compatible.
- The current ComfyUI adapter is local-loopback only. This package is a transfer format, not a remote ComfyUI connection.
- The Kaggle execution notebook and automatic Studio import/recovery are separate next steps; do not treat ZIP creation as completed video generation.
- Keep model weights out of GitHub artifacts unless their licenses and size permit redistribution.

## Generic ComfyUI batch execution

Once a Kaggle session has started a ComfyUI server on loopback and installed the
exact models/custom nodes required by the batch, execute:

```bash
python -m production.kaggle_video_batch_runner build/kaggle-batch/video-batch.zip \
  --server http://127.0.0.1:8188 \
  --output-dir /kaggle/working/studio-video-results
```

The runner checks the live ComfyUI node schema and model-selector choices for
every job before starting any inference. It uploads each localized reference
image, uses the existing Studio `ComfyUIWorkflowVideoAdapter`, downloads the
completed output, and requires both FFmpeg full-stream decoding and FFprobe
inspection before marking a clip successful. It writes a JSON execution report
and a ZIP containing successful video files.

The runner deliberately does not install arbitrary custom nodes or model
weights. If a workflow requires a node/model not already available, it stops
before inference and reports the missing dependency. A Kaggle notebook still
needs to provide the approved batch ZIP as an input and establish the matching
ComfyUI runtime; the runner itself does not submit Kaggle kernels or transfer
private GitHub artifacts.
