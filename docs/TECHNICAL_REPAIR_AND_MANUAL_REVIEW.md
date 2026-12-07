# Technical repair and manual review

## Technical image repair
The correction router sends `technical_image_issue` and `image_decode_failure` to `technical_file_repair`. The browser API exposes:

- `POST /api/technical-image-repair/approve` with `source_file`, `output_file`, `reviewer`, and unique `approval_id`.
- `POST /api/technical-image-repair/execute` with the returned `approval_file`.

Only supported raster images are accepted. Approval fingerprints the source. Execution rechecks that fingerprint, consumes the one-use approval before processing, writes a separate output, and verifies that output can be decoded. The source is never overwritten. The output remains pending human review. Pillow must be installed in the local studio environment.

This is a bounded file-integrity repair, not generative image reconstruction. Corrupt files that Pillow cannot decode fail safely and require replacement from a trusted original.

## Manual review
The router sends uncertain findings, missing frames, and unassigned detections to `manual_review`. Record a human decision with:

`POST /api/manual-review/record`

Fields: `plan_file` (defaults to `build/shot_correction_plan.json`), `asset_id`, `reviewer`, `decision` and optional `notes`. Decisions are `accept_for_manual_work`, `dismiss`, or `needs_more_evidence`.

The decision is stored under `reviews/manual/<asset_id>.json`. It does not authorize generation, alter prompts, modify media, or approve any other correction executor. A separate explicit workflow is required for any subsequent action.
