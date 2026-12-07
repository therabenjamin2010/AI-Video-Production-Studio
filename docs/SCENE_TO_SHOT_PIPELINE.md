# Automatic scene-to-shot production planner

The Studio now has a single planning entry point that connects the existing screenplay parser, storyboard planner, character/environment bibles, visual-reference planner, AI Director cues, visual-style system, aspect-ratio resolver, and character voice workflow.

## Dashboard

Open the Studio dashboard and use **Automatic scene-to-shot production planner**. Enter a safe project ID, title, screenplay, aspect ratio, visual style and frame rate, then build the package. The latest package can be loaded again by project ID.

## Output

Each project is written to `build/scene-to-shot/<project_id>/` and includes:

- `production_package.json` — consolidated project, scene, shot, style, canvas, continuity and production plan.
- `scenes.json` / `shots.json` — ordered breakdown and draft shot specifications.
- `characters.json` / `environments.json` / `visual_references.json` — identity and location bibles plus reusable reference-sheet prompts.
- `voice_assignments.json` / `dialogue_requests.json` — one stable voice identity per character and one request per dialogue block when a cast is supplied.
- `shot_timeline.json` — cumulative scene/shot timing.
- `generation_jobs.json` — paired image-keyframe and video-clip job specifications for every shot.
- `audio_plan.json` — scene music slots and shot sound-effect/ambience cues.
- `continuity_report.json` — current deterministic continuity checks.

## API

```http
POST /api/scene-to-shot/plan
Content-Type: application/json
```

Required fields: `project_id`, `title`, and `screenplay_text`. Optional fields include `visual_style`, `aspect_ratio`, `fps`, `shots_per_scene`, and custom canvas dimensions. A `voice_cast` object can be supplied with the same `assignments` structure used by `voice.casting`; each assignment needs a character ID and voice profile with a stable `voice_id`. Profiles not yet approved are marked for audition/review, not synthesized.

```http
GET /api/scene-to-shot/latest?project_id=my-film
```

## Safety and current limits

- This is a planning/asset-manifest pass. It does not call image, video, TTS, sound-effect or music inference.
- Image and video job specs remain `planned_not_submitted`. They must be reviewed and individually prepared/approved through the unified generation launcher; no bulk inference starts automatically.
- Voice IDs are looked up once per character and reused across dialogue lines. Missing assignments are explicitly reported. Piper synthesis still requires an approved cast and installed local model.
- Music and sound cues are planning slots only. Existing local audio may be matched later through the licensed asset catalog; unmatched cues need a supplied, properly licensed asset.
- Character/environment visual consistency is represented through reference IDs, prompt conditioning and continuity metadata. It is not a guarantee of identical generated faces or sets; local visual QC and human review remain necessary.
- The screenplay parser is convention-based and deterministic. Review scene boundaries, character cues, dialogue and shot prompts before generation.
- Aspect-ratio selection sets a consistent canvas and model-friendly image/video dimensions. A particular model workflow may impose its own supported sizes; validate the workflow and run its smoke test before video generation.


## Preparing jobs in the unified generation launcher

After creating a package, use the **Prepare this package for the generation launcher** section in the same dashboard panel.

1. Set a unique job ID prefix for this preparation batch.
2. Enter the exact image checkpoint path from the resource inventory. For image-only preparation, leave video fields blank.
3. For video jobs, enter the exact inventoried video model path and the validated API workflow template. The selected workflow must already have a successful smoke test for that exact model and workflow revision.
4. Choose image, video or both, then prepare the jobs.
5. Inspect the per-job result. Successful jobs have been persisted through the existing launcher with \`awaiting_approval\` status.
6. Open **Unified generation launcher**, load/select each job, inspect the exact prompt and settings, and approve it individually with a named reviewer. Execution remains a separate explicit action.

API:

\`\`\`http
POST /api/scene-to-shot/prepare-jobs
Content-Type: application/json
\`\`\`

Example body:

\`\`\`json
{
  "project_id": "my-film",
  "job_id_prefix": "my-film-batch-01",
  "server": "http://127.0.0.1:8188",
  "engines": ["image", "video"],
  "image_model_path": "ComfyUI/models/checkpoints/my-checkpoint.safetensors",
  "video_model_path": "ComfyUI/models/diffusion_models/my-video-model.safetensors",
  "workflow_template_path": "workflows/video-api-template.json"
}
\`\`\`

The response is partial-success aware: each shot/engine pair reports \`awaiting_approval\` or a specific validation failure. The full queue is saved to \`build/scene-to-shot/<project_id>/generation-queue.json\` and can be retrieved with \`GET /api/scene-to-shot/queue?project_id=<project_id>\`. The production package is updated with each planned job's queue status and actual launcher job ID.

The bridge never approves, executes, or retries a job. Duplicate IDs are rejected by the underlying launcher. Choose a fresh batch prefix for each new preparation attempt. Video jobs independently re-check pre-generation readiness; only an exact workflow revision with a successful matching smoke test can be prepared.


## Automatic media-to-film assembly

Once the shot jobs have been individually approved and executed, the **Automatic media-to-film assembly** panel can collect their localized outputs and prepare a single edit timeline.

1. Select **Completed video clips only** for a video-only cut, or **Use generated stills as placeholders** to fill missing video shots with completed image jobs.
2. Optionally attach an already-rendered, synchronized audio mix and an existing subtitle file using project-relative paths. The assembler does not synthesize dialogue, invent music/SFX or create subtitle text.
3. Choose **Scan outputs and build timeline**. FFprobe checks each selected media file; the saved `assembly-plan.json` lists shots in screenplay/shot order, duration, media path, dimensions, frame rate and missing assets.
4. Review the full timeline and resolve all missing shots. Only a complete plan can be approved.
5. Enter a reviewer and unique approval ID, choose **Approve reviewed timeline**, then use **Render approved film** as a separate action. The approval is one-use and is bound to the exact plan hash. A changed plan requires a new review and approval.

API routes:

- `POST /api/scene-to-shot/assembly/plan` — build and save an inspection-only timeline.
- `GET /api/scene-to-shot/assembly?project_id=my-film` — load the saved plan.
- `POST /api/scene-to-shot/assembly/approve` — create one-use human approval.
- `POST /api/scene-to-shot/assembly/render` — consume approval and run local FFmpeg.

Example planning body:

```json
{
  "project_id": "my-film",
  "mode": "video_with_stills",
  "audio_file": "build/final_audio.wav",
  "subtitle_file": "build/final_film.srt"
}
```

The final master is written to `build/scene-to-shot/<project_id>/final_film.mp4`. The output canvas and frame rate inherit the scene-to-shot package unless explicitly overridden by the API. Video clips are trimmed to planned shot durations, normalized to the common canvas and concatenated in order; still images are looped for their planned shot duration. The optional audio file is mapped as a single final mix and padded if shorter than the picture. The optional subtitle file is muxed as a subtitle stream.

**Limits:** this stage checks local file existence and FFprobe stream metadata, not visual continuity, lip-sync, dialogue accuracy, color, loudness or creative quality. The optional audio mix must already contain the intended dialogue, music, ambience and effects. Still placeholders are static images, not animated video. FFmpeg and FFprobe must be installed locally. CI uses mocked probes/renderers; actual rendering happens on the user's machine after local generation and explicit approval.

### Dialogue, music and sound-effects integration

The assembly panel can also accept:
- `audio_manifest_file`: a dialogue manifest produced by the voice synthesis workflow. Generated WAV paths are checked and placed on the scene audio timeline using the stable scene/character dialogue IDs.
- `sound_design_plan_file`: a sound-design plan whose matched effects, ambience and music refer to verified local catalog files. Unmatched events remain visible as omissions and are not fabricated.
- `generate_subtitles`: defaults to true when an audio timeline is supplied; SRT captions are built from screenplay dialogue text and muxed into the final film.

When an audio timeline has usable local audio assets, the approved render first runs the existing FFmpeg audio mixer (dialogue, music ducking, ambience and effects), then muxes that final WAV into the picture. If no usable audio files are present, the film is rendered without audio and the missing dialogue/music/effects remain review items. A supplied pre-mixed audio file cannot be combined with separate audio manifests in the same plan.


## Post-render film quality and continuity audit

Every approved assembly render now runs a post-render audit and writes `build/scene-to-shot/<project_id>/assembly-quality-report.json`.

The audit checks:
- Output file existence, video stream, resolution, frame rate and duration against the approved timeline.
- Audio stream metadata and basic peak/mean level checks when a final mix is present.
- SRT structural validity when subtitles are present.
- Character/prop/environment continuity only when a structured observation file is supplied.

Optional `continuity_observations_file` in the assembly plan request points to a project-relative JSON file with the format accepted by `quality.film_continuity.audit_film_continuity`: an ordered `shots` list, each containing `shot_id`, `sequence`, `expected_entities` and `observed_entities`. Each entity uses a stable `entity_id` and may include wardrobe, hairstyle, props, appearance state and environment context fields. Observations must come from human review or a configured detector/recognition workflow; the audit does not inspect pixels or invent identity labels.

The result is `passed`, `review_required`, or `failed`. Missing visual observations intentionally produce `review_required`, even when technical media checks pass. A report is not a release approval. Review it in the dashboard using **Load post-render quality report**, then continue through the existing delivery and release approval gates.

API: `GET /api/scene-to-shot/assembly-quality?project_id=my-film`.

Limitations: technical metadata checks cannot establish that the film looks good, that dialogue is intelligible or correctly spoken, that music is licensed, that lip-sync is correct, or that subtitles match speech. Audio level analysis is not LUFS/true-peak measurement. Human creative review remains mandatory.

Assembly approvals also fingerprint every referenced local picture/audio/subtitle/continuity input with SHA-256. The renderer rechecks these hashes immediately before consuming the one-use approval; changed or missing source assets are rejected and require a fresh plan/review/approval. The optional continuity JSON is validated when the plan is built, not deferred until after rendering.

The final release gate is also linked to this assembly audit: when a scene-to-shot final film exists for the delivery manifest's project ID, the matching assembly quality report must exist and have status `passed`. Its SHA-256 is bound into the release approval and rechecked at confirmation. A `review_required` or `failed` assembly report blocks final release approval.


## Unified final-film review workspace

After rendering, open **Unified final-film review workspace** in the browser dashboard and load the project ID. The panel plays the rendered master, lists each ordered shot with its start/end time and source media, and displays the available dialogue, music, ambience and SFX timeline events, parsed SRT subtitle cues, and continuity/QC findings. Shot cards include one-tap playback navigation to the shot's start time. The reviewer can approve each shot or mark it as needing correction and attach notes. Every shot must receive a decision before the report can be saved.

The review report is bound by SHA-256 to the rendered film, assembly plan and post-render quality report. Any changed source invalidates the sign-off. A film assembled by the scene-to-shot pipeline cannot pass the final release gate without a complete, approved final-film review. The named reviewer and review record are also bound into the one-use release approval.

The workspace uses the existing root-confined `/api/media` endpoint for playback; it does not expose arbitrary filesystem paths. This is a human review/sign-off workflow, not automated visual understanding. The reviewer must actually watch the film and inspect dialogue/audio/subtitle timing. Shot notes are recorded but do not automatically modify media. No publishing or upload is performed.


## Final-film correction handoff

The final-film review cards allow a reviewer to select a structured finding (for example, face appearance mismatch, motion artifact, missing dialogue, audio sync offset or edit issue) and add shot notes. Saving the review stores that finding alongside the shot decision. Selecting a finding marks the shot as needing correction; approving the shot clears the selected finding.

**Build correction handoff** writes `final-film-correction-handoff.json`. It binds the handoff to SHA-256 hashes of the signed review, rendered film, assembly plan, post-render QC report and production package. It routes each finding through the conservative correction router:
- Image appearance/composition findings become image-keyframe regeneration candidates.
- Motion findings become video-regeneration candidates.
- Audio, editing, technical and uncertain findings remain routed to their respective existing correction lanes; they are not converted into generative retries.

For image/video candidates, **Prepare selected image/video retries** creates new generation-launcher jobs using the original planned prompt by default, or a revised prompt only when the reviewer explicitly checks its approval box; dimensions, duration and frame rate remain tied to the original shot plan. The selected model/workflow comes from the scene-to-shot configuration. The current source hashes are rechecked before preparation. The jobs remain `awaiting_approval`; no generation runs and no prompt is rewritten automatically. A revised prompt is accepted only when it is saved in the signed review with explicit reviewer approval. Each retry must still pass the launcher's model/workflow checks and be separately approved and executed through the unified generation launcher.

Audio and editing findings are deliberately handed off as recommendations rather than guessed into arbitrary timeline operations. The reviewer must specify a concrete, safe edit in the existing audio or media correction workspace. If the film, plan, quality report, package or review changes, rebuild the correction handoff. Retry preparation is not an approval, render, or release action.


## Automated correction verification

After a correction generation job finishes successfully, use **Verify completed correction jobs** in the final-film review workspace. The verifier reads the saved generation job record and localized output; it does not regenerate or modify media.

- Image candidates are inspected with FFprobe for a decodable image stream and actual dimensions.
- Video candidates are inspected with the existing video QC probe for a readable video stream, dimensions, duration and frame rate.
- Actual dimensions and frame rate are compared with the original shot's production-package settings.
- Output paths must resolve inside the project root. Candidate SHA-256 and generation-job record hashes are saved.
- Optional structured continuity observations JSON is passed through the existing film continuity audit. It must describe expected and observed entities for each shot, including character/prop IDs and state fields such as wardrobe, hairstyle, props, appearance state and environment context.

A candidate becomes eligible for human review only when technical QC passes. Missing FFprobe, failed decoding, missing streams or mismatched planned dimensions/frame rate block acceptance. When structured continuity observations are absent, the candidate remains **review required**; no pixel-level identity claim is made.

A named reviewer can explicitly accept or reject each technically valid candidate after comparing it with the approved character/environment references and original shot. The decision record is one-time and bound to the exact verification report, source handoff, retry queue, candidate output hash and generation-job record hash. If any of these change, verification must be rerun. Accepted candidates remain separate files: this workflow does not replace the original shot, edit the timeline, reassemble the film, or approve release. Replacement and reassembly remain separate controlled steps.

The verifier checks technical integrity and structured metadata only. It does not independently prove face identity, wardrobe similarity, lip-sync, acting, natural motion or artistic quality. Those require configured local visual adapters and/or human inspection.
