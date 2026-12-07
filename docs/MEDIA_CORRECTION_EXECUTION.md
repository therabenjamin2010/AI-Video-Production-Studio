# Human-approved media correction execution

`quality.media_correction` supports two non-generative correction lanes.

## Audio corrections
An approval JSON names a reviewer, audio timeline, corrected timeline output, final audio output and explicit operations. Supported operations: `set_timing` changes event start/duration; `set_gain` sets an event-specific gain multiplier (0–4). The original timeline is never overwritten. Rendering uses the existing FFmpeg mixer with strict asset checking.

## Editing/timeline corrections
An approval JSON names the shots document, video manifest, corrected shots output and final film output. Supported operations: `set_shot_duration` changes a shot trim duration; `set_shot_order` provides a complete permutation of every shot ID. The corrected shot plan is written separately and passed to the existing FFmpeg film assembler. Source clips are reused; no video generation occurs.

## Approval and replay protection
Run: `python -m quality.media_correction approvals/correction.json --root .`. The approval must have `approved: true`, a named `reviewer`, and an action of `audio_correction` or `editing_timeline_correction`. The executor marks approval consumed before calling FFmpeg. Failed attempts remain consumed; create a fresh reviewed approval after investigating. Paths must be relative to the studio root and cannot escape it.

The executor does not decide what correction to apply. A human authors and approves exact operations. FFmpeg rendering is real when run where FFmpeg and referenced local media exist. Unit tests mock renderers and do not render media.

## Correction-router handoff

For an asset in the correction review queue, the **Bind operations to selected review route** action sends the explicit JSON operations to `POST /api/routed-media-correction/approve`. The server verifies that the asset's advisory route matches the requested lane (`audio_correction` or `editing_timeline_correction`), checks that automatic generation is disabled, and records the asset ID and route in the one-use approval file. The operation list remains human-authored; diagnostics never invent audio gains, timings, shot durations or shot order. Execution is still a separate, explicit FFmpeg action.
