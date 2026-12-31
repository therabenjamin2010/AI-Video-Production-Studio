# AI-Video-Production-Studio
Public source repository for an agentic AI filmmaking and automated movie-production platform. No project-wide license is declared yet; see the commercialization and license audit before reusing or redistributing the code.


## Runtime validation status

See [Runtime Validation Status](docs/RUNTIME_VALIDATION_STATUS.md) for the distinction between CI-tested code and verified runtime outputs. The latest recovered Piper and real-media integration evidence, including its limitations, is summarized in [Real-media acceptance update (2026-12-16)](docs/REAL_MEDIA_ACCEPTANCE_2026-12-16.md).

Before distributing or charging for the Studio, review the [Commercialization and License Readiness Audit](docs/COMMERCIALIZATION_AND_LICENSE_AUDIT.md). The repository does not currently declare a root license, and model/dependency rights must be checked for the exact versions used.

## First real-film production runbook

For the complete operator sequence—from local model readiness and screenplay planning through approved generation, voice/audio, assembly, shot review, controlled revisions, delivery QC and final release readiness—follow the [First-Film Production and Acceptance Runbook](docs/FIRST_FILM_ACCEPTANCE_RUNBOOK.md). It distinguishes automated CI coverage from the local inference and real-media checks that must be performed on hardware you control.




## Multi-engine 3D asset generation

The Studio now defines a hardware-aware routing contract for Hunyuan3D 2.1 shape generation, Stable Fast 3D rapid object generation, and Blender procedural nature assets. TRELLIS.2 is recorded as an optional high-memory backend and remains disabled on the known dual-T4 profile. This is planning/configuration only: model adapters, downloads, inference and real asset validation are not yet installed or executed. See the [multi-engine 3D asset generation guide](docs/MULTI_ENGINE_3D_ASSET_GENERATION.md).

## Blender + Three.js 3D production integration

The existing scene-to-shot package now feeds a shared renderer-neutral 3D manifest used by the Blender headless reference renderer and the embedded Three.js browser preview. This avoids parallel scene/shot registries. The initial Blender worker creates reference stills from approved GLB assets; it does not yet render character animation or final video. See the [Blender + Three.js integration guide](docs/BLENDER_THREEJS_INTEGRATION.md).

## End-to-end scene production and film assembly

The scene-to-shot planner connects screenplay breakdown to reviewed image/video generation jobs. Completed local outputs can then be assembled into an ordered film timeline with optional final audio and subtitles, followed by a one-use human-approved FFmpeg render, post-render technical/continuity audit, and a hash-bound scene-by-scene final-film review before release, with hash-bound correction routing, controlled image/video retry preparation, automated technical verification and human acceptance/rejection of candidate repairs. See [Scene-to-shot planning, generation and assembly](docs/SCENE_TO_SHOT_PIPELINE.md).


## Production workstreams and acceptance status

The consolidated status of automatic editing/assembly, character and scene continuity, dialogue/music/SFX, advanced QC, and Android dashboard operation is in the [Production Workstreams and Acceptance Status](docs/PRODUCTION_WORKSTREAMS_2026-12-21.md). It distinguishes implemented code from real-media work that still needs GPU output and human review.

## SVD XT reference-conditioned video pilot

The separate private Kaggle image-to-video pilot uses a gated Stable Video Diffusion XT model. Its four-secret credential handoff, run procedure, evidence artifact and verified import into the Studio are documented in the [SVD XT reference-conditioned pilot guide](docs/SVD_XT_REFERENCE_PILOT.md). A successful inference is still only a candidate clip: technical QC and human visual review are required before assembly.

## Kaggle output recovery

The existing Wan, Piper and MOSS Kaggle kernels are checked by staggered, bounded recovery jobs. This retrieves completed outputs without starting another GPU run. See the [Kaggle Output Recovery Guide](docs/KAGGLE_OUTPUT_RECOVERY.md) for the UTC/Nigeria schedule, Android artifact retrieval steps and verification criteria.

## Kaggle notebook automation

A manually triggered, private GitHub Actions bridge can submit the versioned Kaggle image-generation pilot to your Kaggle account. Follow the [Kaggle Automation Bridge setup guide](docs/KAGGLE_AUTOMATION_BRIDGE.md) before adding account credentials as GitHub Actions secrets. The notebook itself is [here](notebooks/kaggle_image_generation_pilot.ipynb).


## Automatic script and storyboard engine

The preferred short-form script/storyboard integration uses the existing
[OpenVideoStudio engine](https://github.com/mne03005-png/OpenVideoStudio)
with local Ollama/Qwen inference. It creates scene scripts, recurring
character/environment identity, image and motion prompts, camera notes,
narration and subtitles, then converts and validates the result against this
Studio's schemas. The Kaggle pilot is manual-only and runs static adapter tests
before submitting a GPU job. See the
[OpenVideoStudio Scriptboard Integration Guide](docs/OPENVIDEOSTUDIO_SCRIPTBOARD.md) and the
[production handoff guide](docs/OPENVIDEOSTUDIO_PRODUCTION_HANDOFF.md) for importing the result into the existing review-only generation pipeline. See the [production enrichment guide](docs/OPENVIDEOSTUDIO_PRODUCTION_ENRICHMENT.md) and the [worker execution guide](docs/OPENVIDEOSTUDIO_WORKER_EXECUTION.md) for handing imported jobs to the existing ComfyUI image/video and Piper workers. for character/environment continuity locks, stable voice and narration handoff, licensed music/SFX matching, and prepared image/video jobs.


## Ready-made production profiles

The browser dashboard now has a **Start from a production profile** selector in the project form. Choose Cooking Shorts or Stickman Explainer and tap **Load selected profile**; the profile fills the project canvas, scene timing, shot count, frame rate, visual style and mock-backend settings for editing before saving. The preset endpoint is restricted to these two bundled IDs.

Two starter profiles are available for common production formats: [Cooking Shorts](examples/presets/cooking-shorts.json) (60 seconds, 10 × 6-second scenes, vertical 9:16, authentic smartphone UGC look) and [Stickman Explainers](examples/presets/stickman-explainer.json) (700 seconds, 70 × 10-second scenes, landscape 16:9, hand-inked 2D look). See [preset instructions](examples/presets/README.md). Both profiles deliberately use mock backends until real local models and workers pass readiness checks; they prepare production settings, not real media.

## Video technical QC and reference-conditioned models

A non-destructive FFmpeg/FFprobe report flags black or potentially frozen intervals and records technical stream metadata; it does not replace human visual review. See [Video QC and reference model decision](docs/VIDEO_QC_AND_REFERENCE_MODEL_DECISION.md) and run `python scripts/video_quality_report.py path/to/candidate.mp4 --output build/qc/report.json`.

## Production-quality acceptance

The Studio now has an explicit [production-quality visual and sequence acceptance standard](docs/PRODUCTION_QUALITY_ACCEPTANCE_STANDARD.md). The standard separates technical rendering success from publishable footage and requires human review of subject integrity, continuity, motion, cinematography, temporal stability, audio and final exports.

## Two-shot Wan 2.1 film candidate

A guarded private Kaggle workflow and notebook are prepared for two independently generated Wan 2.1 shots, no-loop assembly, per-shot contact sheets and a hash-verified output bundle. The workflow refuses to submit while the earlier shot-002 Kaggle kernel is queued or running. See the [two-shot film candidate runbook](docs/WAN21_TWO_SHOT_FILM_CANDIDATE.md), [notebook](notebooks/kaggle_wan21_t4_two_shot_film.ipynb), and [GitHub Actions workflow](.github/workflows/kaggle-wan21-t4-two-shot-film.yml). This is a candidate workflow only; no new two-shot GPU inference has been confirmed.

## No-cost GPU pilot

Before spending on hosted compute, read the [No-Cost GPU Pilot Plan](docs/NO_COST_GPU_PILOT.md). It explains the limits of Kaggle, Colab and Hugging Face ZeroGPU, and gives a safe zero-spend experiment. Free notebook GPUs are not a guaranteed full-film video-generation service.

## Remote GPU operation from Android

The supported remote-compute layout runs the Studio dashboard, ComfyUI, model files and FFmpeg together on the GPU computer; Android connects to the dashboard over a private authenticated network. A Codespace is not currently a remote-ComfyUI bridge. Read the [Remote GPU Deployment Guide](docs/REMOTE_GPU_DEPLOYMENT.md) before provisioning compute; it includes security guidance and a no-spend-first checklist.

## Zero-cost offline demonstration

You can exercise the integrated planner and dashboard without a GPU, model downloads, paid APIs or Kaggle:

1. Start the dashboard with `python -m studio_ui.server`.
2. Open `http://127.0.0.1:8765` (or your private forwarded dashboard URL).
3. Open the project section and tap **Run offline demo**.
4. Review the storyboard cards, stage results and audio cue placeholders. The report is saved at `build/offline-demo/offline_demo_report.md`.

The same demonstration can be run from a terminal:

```bash
python -m production.demo --output-dir build/offline-demo
```

This is a simulation of the planning/orchestration path. It creates labelled storyboard placeholders and an audio cue plan; it does **not** generate real AI images, video, speech, music or sound effects. It is useful for checking the workflow and mobile dashboard before any GPU is available.

## Procedural audio drafts when model services are unavailable

The audio pipeline can create deterministic WAV drafts for supported sound effects, ambience and a simple music bed without downloading model weights. These are procedural synthesis—not AI inference—and should be reviewed/replaced before release. See the [Procedural Audio Fallback guide](docs/PROCEDURAL_AUDIO_FALLBACK.md). The integrated FFmpeg smoke test verifies that generated WAV drafts can be mixed into a short assembled video; it uses synthetic video fixtures, not AI-generated footage.

## Browser control panel

A mobile-friendly browser dashboard is available for project creation, visual-style selection, workflow readiness, human approval gates and stage execution.

**Quick launch from Android:** [Open this repository in GitHub Codespaces](https://github.com/codespaces/new?repo=1485286265&ref=main). Follow the [Android-friendly launch steps](docs/BROWSER_CONTROL_PANEL.md#launch-from-github-codespaces-android-friendly). Check your included Codespaces allowance first; the Codespace runs the dashboard/offline demo, not real GPU video inference.

```bash
python -m studio_ui.server
```

Open `http://127.0.0.1:8765`. For private forwarded-port access from another device, see [Browser Control Panel](docs/BROWSER_CONTROL_PANEL.md).

The visual review queue also exposes routed correction actions: image/video retry preparation, explicit audio/timeline operations, technical image-file repair, and manual-review decisions. Technical image repair requires the optional Pillow dependency:

```bash
python -m pip install -r requirements-technical-repair.txt
```

See [Technical Repair and Manual Review](docs/TECHNICAL_REPAIR_AND_MANUAL_REVIEW.md), [Correction Routing](docs/CORRECTION_ROUTING.md), and [Media Correction Execution](docs/MEDIA_CORRECTION_EXECUTION.md). Production stage paths and approval gates are hardened; see [Orchestration Safety](docs/PRODUCTION_ORCHESTRATION_SAFETY.md).

## Initial data foundation

The first versioned JSON Schema contracts are now in `schemas/`:

- `project.schema.json` — project brief and production settings.
- `script.schema.json` — screenplay versions and scene references.
- `scene.schema.json` — scene breakdown, dialogue, location, and continuity.
- `shot.schema.json` — shot planning, camera intent, sound, and generation prompts.
- `asset.schema.json` — media metadata and provenance/licensing.
- `generation-job.schema.json` — resumable jobs and compute estimates.

See [Schema Guide](docs/SCHEMA_GUIDE.md) and [sample project](examples/sample-project.json). Draft 2020-12 schema checks, sample-project validation, and validator unit tests now run in GitHub Actions. Use `python scripts/validate_record.py --schema project --file examples/sample-project.json` to validate a project manifest locally after installing `requirements-validation.txt`. Application-wide validation at every production-stage transition remains future work.


## First storyboard planner prototype

A dependency-free, deterministic shot-plan scaffold is available in `storyboard/planner.py`. It turns a structured scene JSON file into 1–5 draft shots with duration allocation, camera intent, continuity references, and starter image/video prompts. It does **not** call an AI model or generate images/videos; a director or later AI agent must review the draft.

Run with Python 3.10 or newer:

```bash
python -m storyboard.planner examples/sample-scene.json --output /tmp/sample-shot-plan.json
python -m unittest discover -s tests -v
```

The sample input is `examples/sample-scene.json`. Tests cover ordering, duration totals, required fields, and invalid input handling. A JSON Schema validator and automated schema-to-code checks are still future work.


## Screenplay-to-storyboard pipeline

The first connected pipeline now accepts a Fountain-style or conventionally formatted plain-text screenplay and produces eight planning JSON files: a screenplay record, ordered scene breakdowns, linked draft storyboard shots, character and environment bibles, voice briefs, continuity data, and visual-reference plans.

### Run locally

```bash
python -m storyboard.pipeline examples/sample-screenplay.fountain \
  --project-id sample-short-film \
  --script-id screenplay-v1 \
  --title "The Last Light" \
  --output-dir build/storyboard
```

Optional: `--shots-per-scene 3` fixes the number of draft shots per scene (1–5). If omitted, the planner selects a count based on estimated scene duration.

### Current parser scope and limitations

- Recognizes scene headings beginning with INT., EXT., INT./EXT., I/E, or EST.
- Extracts uppercase character cues, dialogue, simple parentheticals, action, and common transitions.
- Derives location, interior/exterior, and basic time-of-day metadata from sluglines.
- Estimates scene duration from extracted word count; this is only a rough planning estimate.
- Requires screenplay formatting to follow these conventions. Complex Fountain markup, dual dialogue, extensions, page breaks, and ambiguous uppercase action may need manual correction.

The parser and shot planner are deterministic scaffolding. They do not yet use Claude, another LLM, or any image/video model. Review the parsed JSON before treating it as production-ready.

Run tests with:

```bash
python -m unittest discover -s tests -v
```


Parser fix: slugline time-of-day detection normalizes the time suffix before classification; the CI suite runs on each push to `main`.


## Automated character voice matching

Character-specific voice matching is a required pipeline stage, not an optional post-production feature. See [Character Voice Workflow](docs/VOICE_WORKFLOW.md) and [Voice Profile Schema](schemas/voice-profile.schema.json).

Each speaking character can be assigned a persistent approved synthetic voice profile. The workflow creates voice briefs, recommends catalog voices, stores a stable voice ID and synthesis settings, and reuses them across scenes. Original synthetic voices are the default; real-person voice references require appropriate permission and rights.

**Current validation boundary:** voice casting is metadata-based recommendation, not acoustic speaker-embedding matching or proof that two characters sound distinct. Piper has generated real WAV dialogue in smoke tests, but timing alignment, emotion control, pronunciation/completeness scoring and cross-scene speaker-identity verification are not yet fully validated. The WAV acoustic audit currently screens duration, loudness, silence and zero-crossing outliers only; it explicitly does not verify speaker identity. Human audition and approval remain mandatory. See [Voice Continuity Screening](docs/VOICE_CONTINUITY_SCREENING.md) and [Character Voice Workflow](docs/VOICE_WORKFLOW.md).


## Character, environment, voice-brief, and continuity foundation

The screenplay pipeline now also emits draft character bibles, environment bibles, per-character voice briefs, and a scene continuity ledger. These are deterministic scaffolds: unknown physical appearance and set details remain blank for human/AI creative review instead of being invented from names or sluglines. Voice briefs remain draft metadata until a human approves a catalog match. Approved profiles can be synthesized through the local Piper adapter described below.

The output directory now contains:
- `characters.json`
- `environments.json`
- `voice_briefs.json`
- `continuity.json`

New schemas: `character.schema.json`, `location.schema.json`, and `continuity-ledger.schema.json`.

The integrated pipeline can be run with the same command shown above. It now writes all eight production planning JSON files. Character role, visual design, wardrobe, environment design, and final voice selection still require review/approval. Continuity checks currently validate basic entity references; they do not yet understand visual changes across frames.


## Visual reference and asset generation planning

The pipeline now creates a visual-reference plan for every detected character and environment. Each receives a deterministic, persistent reference asset ID and a detailed master-sheet prompt (character turnaround/expression sheet; environment geography/layout sheet). Those IDs are attached to relevant storyboard shots so later image/video adapters can reuse the same identity and location anchors. The planner can also create prop reference prompts when explicit prop records are supplied; it does not guess props from screenplay prose.

The output directory additionally contains `visual_references.json`. The records are prompt/metadata plans only: no images are generated yet, and every reference starts as `planned`. Character/environment details not approved in their bibles are explicitly marked as unspecified rather than invented. See `schemas/visual-reference.schema.json`.

Run the pipeline as before; it now writes eight JSON files including `visual_references.json`. The engine remains dependency-free and does not require paid APIs or a GPU.


## Provider-neutral image-generation adapter layer

The new generation package defines a stable request/result contract for image-generation backends. A no-cost mock adapter and runner can validate every visual-reference prompt and write a generation manifest without downloading models, using a GPU, or making network calls:

    python -m generation.runner build/storyboard/visual_references.json --backend mock --output build/generation_manifest.json

Mock results are explicitly marked simulated and never claim that an image file exists. See [Image Generation Adapters](docs/IMAGE_GENERATION_ADAPTERS.md). The next backend planned is a local ComfyUI adapter for compatible open-source models; model licensing, hardware and model downloads will remain explicit rather than hidden.


## ComfyUI open-source image-generation backend

A first real image-generation adapter is now available in generation/comfyui.py. It submits a basic text-to-image workflow to a running ComfyUI server, waits for completion, and records the generated image URL in a manifest. It uses only the Python standard library.

Example (after installing and starting ComfyUI and a compatible checkpoint):

    python -m generation.runner build/storyboard/visual_references.json --backend comfyui --server http://127.0.0.1:8188 --checkpoint YOUR_MODEL.safetensors --output build/comfyui_manifest.json

See [ComfyUI Setup](docs/COMFYUI_SETUP.md). The mock backend remains the default and is safe for offline testing. ComfyUI itself and model weights are not hosted by GitHub or bundled in this repository; they must run on hardware or a hosted machine you control. This first adapter supports basic text-to-image only; reference-image conditioning and automated consistency scoring are future work.



## Character and environment consistency foundation

The ComfyUI adapter now supports standard img2img conditioning from one approved reference image and optional LoRA loading. Reference filenames, conditioning strength, LoRA settings, stable reference asset IDs and a consistency-profile ID flow through the generation request and manifest. Place reference images in ComfyUI's `input/` directory and LoRAs in `models/loras/`.

This is a foundation, not a guarantee of identity preservation: standard img2img does not reliably lock a character's face across new poses and camera angles. IP-Adapter/FaceID integration, multi-reference fusion, automated visual similarity checks and LoRA training are future work. See [Character & Environment Consistency](docs/CHARACTER_CONSISTENCY.md).



## Reusable character and environment consistency profiles

Generation plans can now define approved `consistency_profiles` and assign them to assets using `consistency_profile_id`. Profiles preserve explicit identity, wardrobe, environment and style locks; append negative constraints; and reuse approved reference IDs, a reference image and optional LoRA settings. The runner rejects missing profiles and profiles assigned to the wrong subject, then records the resolved settings in the generation manifest.

See [Consistency Profiles](docs/CONSISTENCY_PROFILES.md) and [Consistency Profile Schema](schemas/consistency-profile.schema.json). This is deterministic prompt/asset conditioning. Automated face recognition, wardrobe-drift scoring and IP-Adapter custom-node workflows are not yet implemented.


## Metadata-based character-to-voice casting recommendations

A deterministic voice-casting engine compares each screenplay character's voice brief with descriptive metadata in a local TTS voice catalog. It checks language compatibility, ranks available accent/pitch/timbre/perceived-age/delivery labels, and proposes stable voice IDs for principal characters. This is metadata-based recommendation—not acoustic voice-embedding matching, proof that two voices sound distinct, or final casting approval. A human must audition and approve the selected voices. Run:

    python -m voice.casting build/storyboard/voice_briefs.json voice_catalog.json --output build/voice_cast.json

See [Voice Casting](docs/VOICE_CASTING.md).

### Approved character dialogue synthesis

The new `voice.synthesis` stage turns parsed dialogue blocks into per-line requests, resolves each line to the character's persistent approved voice ID, and reuses that voice across scenes. It includes a local Piper CLI backend and an explicitly simulated mock backend for offline tests.

After auditioning and approving each profile, set its `model_name` to the local Piper ONNX model path and run:

```bash
python -m voice.synthesis build/storyboard/scenes.json build/voice_cast.json \\
  --backend piper --piper-executable piper \\
  --output-dir build/dialogue_audio \\
  --manifest build/dialogue_audio_manifest.json
```

For a no-audio validation run, use `--backend mock`. The default requires every voice profile to have status `approved`; `--allow-unapproved` is a development-only override. Piper and model weights must be installed locally and their licenses checked. This adapter does not yet provide expressive emotion control, shot-level timing alignment, mixing or automated audio QC. See [Local Voice Synthesis](docs/VOICE_SYNTHESIS.md).


## Audio production timeline and synchronization

The new `audio.timeline` module combines screenplay dialogue, shot durations and the dialogue-audio manifest into a scene-ordered audio timeline. It uses measured WAV durations when available, estimates missing durations transparently, assigns dialogue to a shot by its midpoint, creates planned ambience/music/SFX cue events, and flags dialogue that overruns a scene.

Run after dialogue synthesis (or a mock manifest):

```bash
python -m audio.timeline build/storyboard/scenes.json \\
  build/storyboard/shots.json build/dialogue_audio_manifest.json \\
  --output build/audio_timeline.json
```

See [Audio Timeline](docs/AUDIO_TIMELINE.md). This stage produces a timing plan, not a mixed soundtrack: sound cue assets, lip-sync, overlapping dialogue, expressive pause editing, loudness normalization and final audio rendering remain future work.


## Automated sound design and background music matching

The new `audio.sound_design` stage analyses scene context and shot actions, infers a broad scene mood, selects matching background music, and matches or infers common sound-effect and ambience cues from a local audio catalog. It only selects entries explicitly marked with a verified license status and preserves license/attribution metadata in the plan.

Create a selection plan:

```bash
python -m audio.sound_design build/storyboard/scenes.json \
  build/storyboard/shots.json examples/audio-asset-catalog.json \
  --output build/sound_design_plan.json
```

Then insert those selected audio files into the synchronized timeline:

```bash
python -m audio.timeline build/storyboard/scenes.json \
  build/storyboard/shots.json build/dialogue_audio_manifest.json \
  --sound-design-plan build/sound_design_plan.json \
  --output build/audio_timeline.json
```

See [Automated Sound Design](docs/SOUND_DESIGN.md), [Audio Asset Catalog Schema](schemas/audio-asset-catalog.schema.json), and the [sample catalog](examples/audio-asset-catalog.json).

**Scope:** This is automatic local-asset selection, not generative audio synthesis. The referenced sound files must be supplied locally; catalog license declarations must be checked by the operator. Mood inference is currently rule-based. Automatic music looping, crossfades, dialogue ducking, mixing, mastering and AI-generated bespoke audio remain future work.


## Automatic audio mixing and rendering

The new `audio.mixer` stage uses a locally installed FFmpeg binary to combine the synchronized dialogue, selected music, ambience and sound effects into one WAV or MP3. It applies relative track levels, loops background score to cover its planned scene, ducks music under dialogue with side-chain compression, and applies a limiter/loudness target.

```bash
python -m audio.mixer build/audio_timeline.json \
  --output build/final_audio.wav
```

Install FFmpeg separately. Use `--no-ducking` to disable dialogue ducking or `--strict-assets` to fail when referenced files are missing. See [Automatic Audio Mixing](docs/AUDIO_MIXING.md). This is an automated first mix and still needs listening review; advanced mastering and detailed spatial processing are future work.


## Local AI generation of sound effects and ambience

The `audio.generative` stage now has a real local MOSS-SoundEffect v2 adapter. It generates missing sound-effect and ambience clips, leaves already matched library assets untouched, records per-event failures, and does not pretend simulated mock output is a real file.

Install MOSS-SoundEffect v2 in its own Python 3.12 environment using the upstream instructions in [Generative Audio](docs/GENERATIVE_AUDIO.md), then run:

```bash
python -m audio.generative build/sound_design_plan.json \
  --backend moss --device cuda \
  --music-backend acestep --acestep-server http://127.0.0.1:8001 \
  --output-dir build/generated_audio \
  --output-plan build/generated_sound_design_plan.json
```

For offline pipeline tests, use `--backend mock`. MOSS-SoundEffect v2 is Apache-2.0 and generates effects/ambience up to 30 seconds. It is a large model (about 11 GB of weights) and needs a capable local GPU for practical inference.

**Background music:** ACE-Step 1.5 (MIT) is integrated through its local asynchronous REST API. Start the official ACE-Step server, then add `--music-backend acestep --acestep-server http://127.0.0.1:8001` to the generation command. It creates instrumental scene scores and saves the returned audio locally. See [Generative Audio](docs/GENERATIVE_AUDIO.md) for both model installations and full command options.


## Shot-level visual production engine

The next stage converts every storyboard shot into a reproducible video-generation job. It carries the project, scene and shot IDs; cinematic prompt; negative prompt; duration; resolution; FPS; computed frame count; seed; and continuity/reference IDs. Camera framing, angle and movement are appended to the prompt. A reference map can associate character IDs with approved images placed in ComfyUI's input folder.

Validate the complete shot queue offline:

```bash
python -m generation.video_runner build/storyboard/shots.json --backend mock --output build/video_manifest.json
```

For real generation, export a ComfyUI API workflow for the video model/custom nodes you have installed, wrap it with explicit input bindings, and run:

```bash
python -m generation.video_runner build/storyboard/shots.json \
  --backend comfyui-workflow --workflow-template my-video-workflow.json \
  --server http://127.0.0.1:8188 --output build/video_manifest.json
```

See [Shot-level Video Generation](docs/VIDEO_GENERATION.md) and [Video Job Schema](schemas/video-generation-job.schema.json). A generic workflow-template adapter is used because Wan, LTX-Video, HunyuanVideo and other ComfyUI video graphs have different node inputs; no single hard-coded graph is falsely presented as universal. The adapter records returned media metadata but does not yet download assets into the project library or assemble the final film.


### Shot keyframes before motion generation

Generate one still storyboard keyframe per shot using the existing ComfyUI image backend, then review/approve those frames before rendering motion:

```bash
python -m generation.shot_image_runner build/storyboard/shots.json \
  --backend mock --output build/keyframe_manifest.json
```

Switch `--backend mock` to `--backend comfyui` and provide `--checkpoint` and `--server` for actual local image inference. See [Shot-level Video Generation](docs/VIDEO_GENERATION.md).


## Automated film assembly and subtitles

The first automated film assembly stage is available in `production/assembly.py`. It validates that every storyboard shot has a successfully generated video clip, normalizes clips to a common resolution and frame rate, concatenates them in screenplay order, and optionally muxes the finished dialogue/music/SFX mix plus selectable SRT subtitles into an H.264/AAC MP4.

See [Film Assembly](docs/FILM_ASSEMBLY.md). Example:

```bash
python -m production.assembly build/storyboard/shots.json build/video_manifest.json \\
  --audio build/final_audio.wav --timeline build/audio_timeline.json \\
  --output build/final_film.mp4
```

This first renderer uses straight cuts and does not yet perform advanced transitions, color grading, optical-flow interpolation or automatic lip-sync correction. Real FFmpeg rendering requires completed video assets and a local FFmpeg installation; simulated test results are rejected.


## AI Director / production workflow orchestrator

A dependency-aware workflow controller now coordinates configured production stages. It checks required inputs and outputs, blocks stages until dependencies complete, records resumable state and attempts, and can retry failed commands. Commands execute as argument arrays without a shell.

Try the sample (mock visual/video stages validate the pipeline but do not generate real media):

```bash
python -m production.orchestrator examples/production-workflow.json
python -m production.orchestrator examples/production-workflow.json --run
```

State is saved to `build/production_state.json`. Use `--retry-failed` to retry failed stages or `--force` to rerun configured stages. See [Production Orchestrator](docs/PRODUCTION_ORCHESTRATOR.md) and [workflow schema](schemas/production-workflow.schema.json). This is workflow automation, not yet autonomous creative direction; real model inference still requires an available runtime and model weights.


## AI Director planning layer

The screenplay pipeline now generates an editable `director_plan.json` with scene mood, lighting/performance/music direction, shot-level camera rationale, continuity instructions, transition intent, and inferred sound-effect/ambience cues. Suggested sound cues are attached to storyboard shots for the sound-design matcher.

This first layer is transparent and deterministic (keyword/rule-based), not an LLM and not footage analysis. Recommendations require director review; it generates no media. See [AI Director Planning](docs/AI_DIRECTOR.md). The screenplay pipeline writes the director plan automatically alongside the other planning artifacts.


## Selectable visual styles

The screenplay pipeline supports selectable visual styles: cinematic photorealism, stylized/photorealistic 3D, 2D animation, anime, documentary realism, stop motion, motion graphics, and a balanced hybrid of realistic footage + 3D + motion graphics. It also supports custom style descriptions and a prompt-strength setting. The chosen style is saved as `visual_style.json` and applied to each shot's image and video prompts.

Example:

```bash
python -m storyboard.pipeline examples/sample-screenplay.fountain \
  --project-id sample-short-film --title "The Last Light" \
  --visual-style balanced_hybrid --style-strength 0.8
```

For a custom look, use `--visual-style custom --custom-style-description "..." `. See [Visual Style Selection](docs/VISUAL_STYLE_SELECTION.md).

This is prompt conditioning, not a guarantee of exact rendering. Style strength is currently prompt metadata, not a calibrated model control. Scene-level overrides and hybrid component declarations are available through the Python configuration API; automatic preview rendering and model-specific controls remain future work.


## Character intelligence and continuity audit

The screenplay pipeline now writes `continuity_report.json` with structured checks for unresolved character/location references, duplicate IDs, incomplete or unapproved character/environment baselines, stable character voice-profile IDs, missing consistency profiles and identity/wardrobe locks, and missing character references. It records per-scene character/wardrobe/voice/location state and per-shot reference, style and screen-direction guidance. See [Continuity Engine](docs/CONTINUITY_ENGINE.md).

The audit is metadata-based: it does not perform face recognition, image similarity scoring, prop detection or visual-change inference. Unspecified appearance and wardrobe details remain review items rather than being invented.


## Visual asset quality control

A local still-image QC stage now inspects generated image files from a generation manifest:

```bash
python -m quality.visual_qc build/keyframe_manifest.json \\
  --base-dir . \\
  --output build/visual_qc_report.json
```

Install Pillow (`python -m pip install Pillow`) for decoding, dimensions, aspect-ratio and near-blank checks. The engine also checks missing/empty files, exact duplicates, failed generation jobs and simulated outputs. It never treats mock outputs or undownloaded remote URLs as inspected images. See [Visual Quality Control](docs/VISUAL_QUALITY_CONTROL.md).

Important boundary: this milestone is image-file integrity and basic technical QC, **not** semantic visual intelligence. It does not yet recognize characters/faces, compare wardrobe or props, or verify environments and style. Those capabilities require approved reference images and a separately configured local vision model; no paid API or model inference is silently used.


## Reference-based semantic visual consistency

An optional local embedding comparison stage is available in `quality/semantic_consistency.py`. It compares generated character, environment, prop or style images against approved reference images and flags low-similarity results for review. It uses a pluggable embedding interface for testing and an optional OpenCLIP adapter for local inference. Example input and setup are documented in [Semantic Visual Consistency](docs/SEMANTIC_VISUAL_CONSISTENCY.md).

The OpenCLIP adapter requires a compatible local checkpoint supplied explicitly with `--checkpoint`; it does not download model weights. Similarity is a broad visual-feature signal, not proof of identity, wardrobe continuity or prop correctness. Calibrate thresholds for the selected model and workflow, and keep human approval in the loop.


## Visual review and controlled regeneration

Combine technical image QC with optional local semantic similarity checks, then produce a per-asset review package and bounded, human-approved regeneration queue:

```bash
python -m quality.review build/keyframe_manifest.json build/visual_qc_report.json --semantic-report build/semantic_visual_report.json --max-attempts 2 --output build/visual_review_package.json
```

Without a semantic report, technically inspected assets are labelled `technical_pass`, not full semantic passes. Regeneration is never automatic; original prompts and conditioning are preserved for operator-approved retries. See [Visual Review and Controlled Regeneration](docs/VISUAL_REVIEW_AND_REGENERATION.md).


## Video clip quality inspection

After a real ComfyUI video-generation run, inspect the resulting clips with local FFmpeg tools:

```bash
python -m quality.video_qc build/video_manifest.json --base-dir . --output build/video_qc_report.json
python -m quality.review build/video_manifest.json build/video_qc_report.json --max-attempts 2 --output build/video_review_package.json
```

The review engine accepts the video runner's `succeeded` status and matches requests/results by `job_id` as well as `asset_id`. Install FFmpeg (including `ffprobe`) locally. Video QC validates stream metadata only; it does not perform semantic video analysis or automatically regenerate clips. See [Video Quality Control](docs/VIDEO_QUALITY_CONTROL.md).


## Sampled-frame video understanding

The optional video-understanding stage samples frames from generated clips with FFmpeg and compares each sample against explicitly approved character, environment, or prop references using a local OpenCLIP checkpoint. See [Sampled-Frame Video Understanding](docs/VIDEO_UNDERSTANDING.md).

It is a broad image-feature similarity check, not face recognition or proof of continuous character/wardrobe/prop consistency. The resulting `results` array can be supplied to `quality.review` as its optional `--semantic-report`, alongside the technical QC report:

```bash
python -m quality.video_understanding video_understanding.json --base-dir . \
  --checkpoint /path/to/local/openclip-state-dict.pt --samples 5 \
  --threshold 0.72 --output build/video_understanding_report.json

python -m quality.review build/video_manifest.json build/video_qc_report.json \
  --semantic-report build/video_understanding_report.json \
  --max-attempts 2 --output build/video_review_package.json
```

This optional stage requires locally installed FFmpeg/FFprobe, compatible PyTorch/OpenCLIP/Pillow dependencies, and a user-supplied compatible checkpoint. It does not download model weights or execute inference in GitHub Actions.


## Temporal motion consistency diagnostics

The optional temporal stage samples adjacent frames and uses OpenCV frame differences plus Farneback optical flow to flag abrupt visual changes and unusually static stretches:

```bash
python -m quality.temporal_consistency temporal_manifest.json --base-dir . \
  --samples 15 --cut-threshold 0.38 --freeze-threshold 0.008 \
  --freeze-window 3 --output build/temporal_consistency_report.json
```

Install OpenCV locally (`python -m pip install opencv-python`) alongside FFmpeg/FFprobe. This is motion-signal triage, not character or object tracking, face recognition, action understanding or proof of natural motion. Intentional still shots can be flagged and human review remains necessary. See [Temporal Motion Consistency Diagnostics](docs/TEMPORAL_CONSISTENCY.md).


## Character detection and tracking foundation

The new `quality.character_tracking` module associates explicit bounding-box detections across frames using intersection-over-union (IoU), assigns short-term track IDs, and audits supplied character labels for duplicate detections and missing expected subjects.

Run it with a detector/recognizer-produced JSON manifest:

```bash
python -m quality.character_tracking character_detections.json \
  --iou-threshold 0.3 --max-gap-frames 1 \
  --output build/character_tracking_report.json
```

See [Character Detection and Tracking](docs/CHARACTER_TRACKING.md) and [input schema](schemas/character-tracking-input.schema.json). IoU tracking is not face recognition: identity labels must be supplied by a separately configured local detector/recognizer or operator. This module does not infer character identity, and its track IDs must not be treated as character IDs.


## Local face detection and character-reference matching

A new optional identity-review stage detects faces in approved character portraits and sampled video frames, then compares face embeddings through a pluggable local model adapter. The OpenCV YuNet adapter detects face boxes only; a separately supplied local face-embedding implementation is required for identity matching. Ambiguous and low-confidence matches remain unassigned for human review.

See [Face Identity Matching](docs/FACE_IDENTITY_MATCHING.md) and [input schema](schemas/face-identity-input.schema.json). No face-recognition weights are bundled or downloaded, and CI uses fake adapters rather than claiming real inference. Choose model weights with suitable licensing and calibrate thresholds before production use.


## Audio quality control

A local FFprobe/FFmpeg QC stage now checks audio file availability, stream metadata, duration, sample rate, channels, and approximate peak/mean levels. It flags missing streams, possible clipping and near-silent files for review.

See [Audio Quality Control](docs/AUDIO_QUALITY_CONTROL.md) and [manifest schema](schemas/audio-qc-manifest.schema.json). FFmpeg `volumedetect` is not an integrated LUFS/true-peak meter, and no speech, voice-identity, lip-sync or subjective listening assessment is claimed.


## Film delivery, integrity and provenance

The final delivery manifest inventories film/audio/subtitle/artwork files, checks their presence, computes SHA-256 hashes, records file sizes, and carries operator-supplied model/source/license metadata. Missing deliverables block release; missing license declarations require review.

See [Delivery and Provenance](docs/DELIVERY_AND_PROVENANCE.md) and [delivery input schema](schemas/delivery-input.schema.json). This does not independently verify licenses, copyright ownership or publishing rights, and it does not upload or publish files.


## Landscape, vertical and square delivery exports

The export stage renders reviewed masters into 16:9 landscape 1080p, 9:16 vertical 1080p and 1:1 square 1080p files. It defaults to a full-frame pad strategy; center-crop mode is available but requires manual reframing review.

See [Multi-Format Export](docs/MULTI_FORMAT_EXPORT.md). Subject-aware reframing, platform-specific upload, captions reflow and publication automation are not part of this local FFmpeg export stage.

## Complete production workflow

See the [End-to-End Production Workflow](docs/END_TO_END_WORKFLOW.md) for the ordered local process from screenplay parsing through character/voice setup, visual and video generation, sound design, quality control, film assembly, aspect-ratio exports and delivery provenance. It also distinguishes tested software contracts from model inference that still requires local weights and compatible compute.


## Integrated production studio

The new integrated workflow builder connects screenplay planning, human creative approval, character/environment reference generation, ComfyUI asset transfer, shot keyframes, reference-conditioned video generation, video QC/review, approved character voice casting, local TTS, sound design/generation, audio timeline/mixing/QC, film assembly, platform exports and delivery provenance.

Start with [Integrated Production Studio](docs/INTEGRATED_PRODUCTION_STUDIO.md) and [project configuration template](examples/integrated-project.template.json). Build a project workflow with `python -m production.workflow <project-config.json> --output build/integrated_workflow.json`, inspect it, then execute ready stages with `python -m production.orchestrator build/integrated_workflow.json --run`. Missing models, inputs or approvals remain blocked/configuration-required; mock outputs are never treated as real media.

The integrated workflow also transfers generated character/environment references and shot keyframes through ComfyUI's input API, then passes shot-specific reference filenames into the video workflow. Optional voice-catalog matching now has an explicit human approval step before local TTS synthesis. Configuration is described by `schemas/integrated-project.schema.json`.

The integrated runner now localizes generated ComfyUI video clips before FFprobe/FFmpeg processing and can optionally schedule temporal-motion diagnostics, OpenCLIP sampled-frame checks, supplied character-detection tracking, local face-reference matching, and still-image semantic comparison. These advanced checks are enabled only when their required local inputs and model checkpoints are configured.

Reference-image and shot-keyframe handoffs now produce local manifests consumed by the still-image QC engine. Video outputs are localized before technical inspection and final assembly; optional frame-level, temporal, face and tracking diagnostics can be added to the human video-approval gate.


## Local model and hardware resource manager

The dashboard can scan configured model directories, inventory common open-source weight formats, and report detected CPU/RAM/NVIDIA GPU and local media tools. The inventory is metadata-only and marks runtime compatibility as unverified until a real local inference test. See [Local Resource Manager](docs/LOCAL_RESOURCE_MANAGER.md).

The resource manager now includes conservative runtime readiness assessments and operator-triggered local smoke tests: Piper voice synthesis, ComfyUI checkpoint image generation, and ComfyUI video workflows supplied in API format. Smoke-test outputs are saved under `build/smoke-tests/` and remain subject to human review. No models are downloaded and no paid inference APIs are used. See [Local Resource Manager](docs/LOCAL_RESOURCE_MANAGER.md) for setup, safety limits and workflow-template requirements.


The local resource manager also validates operator-supplied ComfyUI API video workflows against the running server's node/input metadata before a video smoke test. It reports missing custom-node classes, missing required inputs, invalid binding paths and likely model-selector mismatches; this is read-only validation, not a generation run. See [Local Resource Manager](docs/LOCAL_RESOURCE_MANAGER.md).


A model-family ComfyUI workflow builder now wraps an operator-exported API graph with explicit prompt, dimension, frame/duration, seed and reference bindings. It supports Wan, LTX-Video, HunyuanVideo and generic family labels without fabricating node graphs. Validate the result against the installed ComfyUI server before running a local video smoke test. See [Local Resource Manager](docs/LOCAL_RESOURCE_MANAGER.md).


### Automatic ComfyUI workflow-to-model matching

The resource manager can compare an API-format video workflow's exact model-selector values with both the saved local model inventory and the active ComfyUI node choice lists. It reports confirmed selector availability, missing models/nodes and cases needing review. Matching never guesses model architecture or edits the workflow; even a confirmed match must pass an explicit local inference smoke test. See [Local Resource Manager](docs/LOCAL_RESOURCE_MANAGER.md).


### Hardware-aware video workflow settings

The local resource manager can recommend conservative video dimensions, FPS, duration and frame count using the latest detected system RAM/NVIDIA VRAM and the selected workflow's aspect ratio. The dashboard can copy the recommendation into editable builder fields, but never changes a saved workflow automatically. These are generic heuristics—not model memory estimates or runtime guarantees—and must be followed by a local inference smoke test. See [Local Resource Manager](docs/LOCAL_RESOURCE_MANAGER.md).


## Integrated pre-generation readiness gate

The local resource manager now combines ComfyUI workflow validation, exact model-selector matching, hardware recommendations and video smoke-test evidence in one inspection-only readiness assessment. It distinguishes blocked, review-required, ready-for-smoke-test and smoke-test-passed states. Smoke-test evidence is tied to the exact workflow-template SHA-256 so edits invalidate prior success. The assessment never starts generation or changes a workflow. See [Local Model and Hardware Resource Manager](docs/LOCAL_RESOURCE_MANAGER.md).


## Unified human-approved generation launcher

The dashboard can prepare local ComfyUI image and video jobs, require a named one-use human approval, execute approved jobs in a background worker, localize outputs and persist status/progress/failure records. Video jobs are gated by current workflow readiness and the exact smoke-tested model. See [Local Model and Hardware Resource Manager](docs/LOCAL_RESOURCE_MANAGER.md).


## Automatic scene-to-shot production planner

The Studio dashboard now provides a single screenplay-to-production planning pass. It combines the existing scene parser, storyboard/shot planner, character and environment bibles, visual references, selectable visual styles, aspect-ratio canvas, stable per-character voice assignment, dialogue requests, shot timing, sound/music cue planning and paired image/video job specifications. Packages are saved under `build/scene-to-shot/<project_id>/`. The planner is inspection-only: generation jobs are not submitted and no voice/audio inference is started. Review the package, then use the unified generation launcher for individually approved jobs. See [Automatic Scene-to-Shot Pipeline](docs/SCENE_TO_SHOT_PIPELINE.md).

The scene-to-shot planner also includes a guarded bridge to the unified generation launcher. It prepares one persisted image/video job per selected shot using exact local model paths and a validated video workflow, records partial failures, and leaves every job awaiting individual named human approval. See [scene-to-shot job preparation](docs/SCENE_TO_SHOT_PIPELINE.md#preparing-jobs-in-the-unified-generation-launcher).


## Replacement revisions, review and release

Controlled shot replacement now produces a separate assembly revision rather than changing the original film. The Studio browser workspace can prepare a revision from accepted correction jobs, prepare a one-use render approval, render the revision, and load that revision into its own scene-by-scene review.

For release, set the delivery configuration's **Selected assembly revision ID** and point **Reviewed master film path** to that revision's `final_film.mp4`. The delivery controller carries the revision ID into the manifest and points its film-master asset at the selected revision. The release gate then requires the revision's own passed assembly QC and signed review, and binds those records to the one-use release approval. See [controlled replacement and revision reassembly](docs/SHOT_REPLACEMENT_AND_REVISION_REASSEMBLY.md).

CI validates the revision workflow with synthetic media and mocked FFmpeg/quality adapters. It does not run local model inference or certify creative quality; the final real-media test still has to be run on the production computer.


## Kaggle GPU preflight notebook

A safe, diagnostic-only notebook is available at [Kaggle GPU Preflight](notebooks/kaggle_gpu_preflight.ipynb). Import it into a private Kaggle notebook, enable the GPU accelerator if your account has quota, and run the cells to record GPU/VRAM and runtime details. It does not download models, expose a server, or generate media. Use the results to decide whether a small licensed image-model pilot is realistic before attempting video generation.

## Real-media integration smoke (December 2026)

The [real-media integration workflow](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/49083605957) passed with a recovered Wan 2.1-generated clip, two Piper-generated narrator lines across two scenes, project-original procedural ambience/music, and FFmpeg landscape (1280×720), portrait (720×1280), and square (1080×1080) exports. The smoke uses the public-domain `en_US-kristin-medium` voice model and preserves its model card in the artifact.

This is a 7.125-second one-shot integration test: the single Wan shot is looped to cover narration. It proves the real video → TTS → audio → assembly path, but it is **not** a finished multi-shot film. Visual character identity across independent shots and MOSS model inference remain unverified. Procedural audio is the default so missing MOSS weights do not block rough-cut production. See [six-task blocker resolution and acceptance gates](docs/SIX_TASK_END_TO_END_BLOCKER_RESOLUTION.md).

## AI Script Writing Engine

The browser dashboard now includes a local open-source AI script-writing workspace for idea generation, story development, full screenplay writing, episodic writing and script editing. It connects to a local Ollama-compatible model, saves drafts, and hands reviewed screenplays to the existing scene-to-shot production planner. See [AI Script Writing Engine](docs/AI_SCRIPT_WRITING_ENGINE.md). The first version requires Ollama and model weights on the computer running the Studio; it does not require a paid API key.

## Reference-conditioned video pilot

The isolated Stable Video Diffusion XT 1.1 feasibility pilot uses an approved input image and a dedicated private Kaggle kernel. It is deliberately manual-triggered so the reference dataset can be attached first. See [SVD XT pilot setup and run instructions](docs/SVD_XT_REFERENCE_PILOT.md). The pilot is experimental and does not establish production quality or commercial-use rights.
