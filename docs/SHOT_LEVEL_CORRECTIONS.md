# Shot-level correction briefs

Generate a targeted correction plan from the visual review queue:

```bash
python -m quality.shot_correction build/visual_review_package.json \
  --sequence-report build/sequence_continuity_report.json \
  --output build/shot_correction_plan.json
```

Each brief links the affected asset and shot to the original positive/negative
prompts and preserves the original canvas, seed, reference asset IDs, reference
image, reference strength, LoRA and consistency profile settings. Suggested
actions are scoped to reported issues such as missing/extra entities, duplicate
detections, unmapped detections, and flagged face/hairstyle/wardrobe/prop/
environment regions.

The tool deliberately does not rewrite the prompt or execute generation.
A missing frame sample is treated as an analysis-input problem, not proof of a
bad image. A reviewer must inspect the original media, approve the diagnosis,
write a revised prompt and use the separately gated regeneration workflow.


## Human-approved revised prompt handoff

The browser workspace now exposes an editable revised-prompt field for each queued
shot correction. A reviewer must provide their name and explicitly approve the
revised prompt through `POST /api/shot-correction/approve`. The approval record
stores the complete original regeneration request alongside the revised prompt.
The original negative prompt, canvas dimensions, seed, reference IDs and image,
reference strength, LoRA settings, consistency profile, and request identity are
locked to that original request.

To execute, the asset must also have an approved retry in
`build/approved_regeneration_requests.json`. The regeneration executor uses the
human-approved revised positive prompt only when the correction approval exists
and its saved original request exactly matches the approved retry request.
Otherwise it uses the original approved prompt. The correction approval is marked
as started before ComfyUI inference and cannot be replayed after a crash or
failure. Successful output remains pending human visual review.

This is a human-authored prompt handoff, not automatic prompt engineering. The
UI does not call an LLM or alter prompts on its own. Real generation still
requires a reachable ComfyUI server and an installed local checkpoint.


## Evidence-linked correction guidance

The correction planner can now accept optional character-review, unified visual
consistency, face, region, temporal-motion and video-QC reports. Each shot brief
retains the exact matching diagnostic records, including flagged region types,
similarity scores, temporal timestamps/measurements and video issue codes.
Multiple region findings for one asset are retained rather than overwritten.

Where a supported finding is present, the planner adds a narrowly scoped review
action. For example, an abrupt temporal change directs the reviewer to inspect
the flagged timestamp; a low-motion stretch asks the reviewer to compare the
interval with the intended action; a video stream issue recommends checking
technical export before regenerating visual content. Missing/low-confidence face
detection is distinguished from a measured face-appearance mismatch.

These are evidence-linked suggestions, not automatic diagnoses. Similarity and
motion thresholds can produce false positives; intentional cuts, stillness,
occlusion and stylistic choices must be considered by a human. The system does
not modify prompts, approve findings, or execute generation.

The planner also separates broad semantic-reference review from hard technical
image-integrity failures. Semantic similarity asks for a human comparison against
the approved reference and shot intent; technical image failures recommend
checking file integrity and export before replacing creative content.


## Correction-method routing

Every generated correction brief now includes a conservative `correction_route` with an advisory action, matched issue codes, diagnostic evidence sources and required inputs. The browser workspace displays this route beside the brief. Supported lanes include image keyframe regeneration candidate, video regeneration candidate, editing/timeline correction, audio correction, technical file repair and manual review. Uncertain or missing evidence (including absent frames and unmapped detections) takes precedence and routes to manual review. Routes never execute work or change the existing approval state. See `docs/CORRECTION_ROUTING.md` for the routing policy and current limitations.
