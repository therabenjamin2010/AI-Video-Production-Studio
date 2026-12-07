# Visual Production Workspace

The browser panel includes a read-only workspace for locally generated media.

## What it displays
- Character, environment and prop reference images from the reference manifest and asset bridge.
- Shot keyframes from the keyframe manifest and shot-reference bridge.
- Video previews from the localized video manifest.
- Generated character dialogue audio from the dialogue audio manifest.
- Voice IDs and approval states from the approved cast or casting recommendation file.
- The current human-gated regeneration queue from the video review package.

## Human-approved regeneration

1. Inspect a queued shot and select **Approve retry**. The approval record preserves the original prompt, negative prompt, canvas dimensions, seed, reference image, reference strength and LoRA settings.
2. Select **Execute approved retry** only after approval. Supply the reachable ComfyUI server URL and the exact checkpoint filename already installed in that ComfyUI instance.
3. The executor accepts only approved requests and the real ComfyUI adapter; mock generation is rejected. Each approved request can be executed only once, including failed attempts.
4. Successful output is downloaded into `build/regenerated_keyframes/`, uploaded to the ComfyUI input folder for future conditioning, and technically inspected. Results are written to `build/regeneration_results.json` and appear in the workspace marked **pending human review**. They are not automatically promoted to an approved character reference.

The browser host must be able to reach the ComfyUI server. A ComfyUI server running only on a different device or private network may not be reachable from a hosted Codespace. This feature does not download model weights or install checkpoints.

## Security
- The media endpoint is protected by the same bearer token as the API.
- Only image, video and audio extensions are served.
- Absolute paths outside the studio root and relative path traversal are rejected.
- The gallery serves local media only. The explicit regeneration endpoint accepts only a human-approved request and a ComfyUI adapter; it does not execute arbitrary shell commands.

## Important limitations
- The workspace can only preview real local media files. Mock/simulated outputs are not presented as generated media.
- Voice assignment display is metadata; it does not audition or evaluate voice quality.
- Review queue items are displayed for operator attention. Regeneration still requires a deliberate, separately configured workflow and human approval.
- No automatic face recognition, character identity verification or semantic visual judgment is implied by a gallery preview.

## Unified visual consistency panel

The workspace reads an optional `build/visual_consistency_report.json` (or
`visual_consistency_report.json` at the project root). When present, it displays
the total number of checked shots, pass/review/blocked counts, each shot's decision,
and the status of enabled checks such as technical QC, face, wardrobe/region,
semantic, temporal, video and audio.

A matching report entry is attached to a gallery asset by its asset ID (or job ID).
This is a read-only display: it does not run model inference, approve a shot, or
promote a regenerated image into an approved reference. Missing reports are
shown explicitly rather than being interpreted as a pass.

To produce the report, run the unified report builder with the generation manifest
and the relevant reports. Save its JSON output to
`build/visual_consistency_report.json`, then select **Refresh assets** in the browser.


## Appearance candidate suggestions

The workspace also reads an optional `build/appearance_candidate_report.json`
(or a root-level `appearance_candidate_report.json`) and displays the top
candidate matches for each detection. The panel shows up to three ranked
entity candidates and their similarity scores.

This is strictly a suggestion view. It does not approve identities or change
the continuity graph. Every candidate must be confirmed by a human and entered
through the existing human identity review workflow. The report is generated
separately with a configured local appearance embedder; no embedding model or
weights are bundled by this workspace.


## Unified character continuity review

The workspace optionally reads `build/character_review_package.json` (or a
root-level package) and displays a shot-by-shot combination of appearance
candidate suggestions, character tracking results and film-level continuity
status. Each row includes its review decision and reason codes.

The package is created separately with `python -m quality.character_review`.
This panel is informational and read-only. Candidate identity suggestions are
never approved automatically, and no visual inference runs inside the browser.


The character continuity panel also displays the optional sequence-level
continuity status for each shot, including missing and unexpected entity IDs.
Generate `build/sequence_continuity_report.json` with
`python -m quality.sequence_continuity`, then include it as
`sequence_continuity_report` when rebuilding the unified character review
package. The workspace remains read-only; review findings do not approve or
execute regeneration automatically.


## Shot-level correction briefs

The review queue can display optional targeted correction briefs from
`build/shot_correction_plan.json`. Generate them with
`python -m quality.shot_correction build/visual_review_package.json
--sequence-report build/sequence_continuity_report.json`. The brief identifies
the reported issue and suggested narrow correction while retaining the
original prompt, reference IDs/images, seed, dimensions, LoRA and consistency
settings. It is a draft only: the workspace does not rewrite prompts, approve
changes or execute generation from the brief.


A **Build correction briefs from available QC reports** control is available beside
the review queue. It reads the current visual review package and any matching
sequence, character, unified visual, face, region, temporal and video reports
already present in the project's `build/` folder, then writes
`build/shot_correction_plan.json`. This removes the need to run the correction
planner CLI manually. It does not run missing QC engines, alter prompts or
approve a retry.


## Approved audio and edit corrections
The browser workspace now includes a correction request editor. It accepts an explicit JSON operation list, requires a named reviewer and unique approval ID, then saves a one-use approval record. The user must separately confirm execution. Audio supports event timing and gain changes; editing supports shot duration and complete shot reordering. The executor writes corrected manifests separately and uses the existing FFmpeg audio mixer or film assembler. It does not regenerate media. See `docs/MEDIA_CORRECTION_EXECUTION.md` for the exact request fields and safety rules.


## Approved video clip retries

The workspace's **Approved video clip regeneration** panel accepts the original
video-generation request, approved keyframe path, ComfyUI input filename and workflow
template path. Saving approval fingerprints the still; execution uploads that exact
still to ComfyUI's input folder and runs the selected local video workflow. A successful
clip is localized and appears in the asset gallery as a separate video retry with
pending human review. It is not promoted to an approved keyframe and is not inserted
into the edit automatically. See [VIDEO_REGENERATION_EXECUTION.md](VIDEO_REGENERATION_EXECUTION.md)
for the request schema and command-line alternative.
