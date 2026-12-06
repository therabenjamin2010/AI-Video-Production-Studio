# AI Video Production Studio — Architecture

## Mission
Build a modular, mobile-manageable filmmaking platform that takes a creative brief through screenplay, scene breakdown, storyboard, consistent visual assets, audio, editing, quality checks, and final export.

## Constraints
- Development is managed from an Android phone using ChatGPT and GitHub's web interface.
- No Claude Code or desktop IDE is required.
- Initial cash budget is zero.
- Prefer free/open-source software and open-weight models.
- Do not assume GPU inference, hosted APIs, or cloud storage are free.
- Keep model providers replaceable through adapters.
- Mark every capability as planned, implemented, tested, or deployed honestly.

## Pipeline
1. Creative brief and story development.
2. Screenplay and dialogue.
3. Character, location, prop, wardrobe, and style bibles.
4. Scene breakdown and shot list.
5. Storyboard frames and animatic.
6. Image/video/3D generation through interchangeable backends.
7. Character-specific voice assignment and matching; dialogue synthesis, music, ambience, and sound effects.
8. Timeline editing, compositing, subtitles, and rendering.
9. Continuity and technical quality control.
10. Export, provenance report, and project archive.

## Core components
- **Project manager:** projects, versions, assets, approvals, and status.
- **Director/story agent:** treatment, screenplay, revisions.
- **Script supervisor:** scene breakdown, character/environment bibles, voice briefs, and continuity ledger.
- **Production designer:** character/location/prop bibles and visual references.
- **Storyboard planner:** shots, camera intent, timing, and storyboard assets.
- **Generation planner:** selects model/workflow adapters based on task, license, and available compute.
- **Media workers:** image, video, 3D, speech, music, and SFX tasks.
- **Editor:** deterministic timeline manifest and FFmpeg rendering.
- **Quality supervisor:** technical checks and assisted continuity review.

## Candidate technology (not yet validated)
- ComfyUI: node-based image/video workflow execution.
- Wan 2.2: candidate open video-generation model; verify exact checkpoint license and hardware requirements.
- Qwen Image: candidate image-generation model; verify exact checkpoint license and hardware requirements.
- Blender: 3D, layout, and previs.
- FFmpeg: media assembly and conversion.
- Whisper/WhisperX: speech recognition and alignment candidates.
- Kokoro: text-to-speech candidate; verify license and voice terms.
- LangGraph: optional orchestration candidate; compare with a simpler persisted state machine.

No candidate is considered integrated until its license, runtime, and a real test are documented.

## Data model
Persist versioned records for Project, Script, Character, Location, Prop, Scene, Shot, StoryboardFrame, MediaAsset, GenerationJob, EditTimeline, and QCReport. Use stable IDs and retain source references, prompts, model/checkpoint versions, seeds where available, checksums, and license/provenance metadata.

## Reliability and safety
- Jobs should be resumable and retries capped.
- Keep source assets immutable; edits reference assets.
- Never commit API keys, tokens, passwords, or private data.
- Do not commit large model weights; store them outside Git history.
- Check code licenses separately from model-weight and dataset terms.
- Require human approval for creative milestones and external publication.
- Make a mock mode so orchestration and tests work without GPU access.

## Initial repository layout
```text
docs/                 architecture and technical decisions
schemas/              JSON schemas for project, shot, asset, and job
agents/               role instructions and structured task contracts
story/                 screenplay and scene breakdown
continuity/            character, location, prop, and wardrobe records
storyboard/            shot planning and storyboard asset management
adapters/              image, video, audio, 3D, and render interfaces
workers/               optional compute workers
editing/               timeline manifests and FFmpeg integration
quality/               technical and creative QC
tests/                 unit, integration, and workflow tests
```

## First vertical slice
Build a model-independent path first: create a project brief, store a screenplay, break it into scenes and shots, generate a storyboard plan with placeholder frames, and export a production packet. This gives us useful functionality before GPU inference is available.


## Character voice matching (required)
Every speaking character receives a persistent approved synthetic voice profile. The voice pipeline runs after screenplay parsing and character-bible creation, and before dialogue synthesis and final editing. It creates voice briefs, auditions candidate voices, checks cast distinctiveness, records the approved voice ID and synthesis settings, reuses them across all scenes, and generates per-line dialogue audio with timing metadata. Quality checks cover pronunciation, dialogue completeness, pacing, emotional delivery, clipping, and cross-scene voice consistency.

Use original synthetic voices by default. A real person's voice reference or clone requires appropriate permission and rights, recorded in the profile provenance. Keep a mock adapter for zero-cost development and verify each TTS model's code license, weight license, language support, and compute needs before integration.


## Visual reference engine — implemented planning layer
The `visuals.references` module creates deterministic reference-sheet asset records for character and environment bibles, plus optional explicitly supplied props. It assigns stable IDs, generates detailed reference prompts, updates the bibles with reference IDs, and attaches applicable IDs and continuity guidance to each shot's generation record. It does not infer unapproved physical/set details and does not generate images. Image-model adapters, actual asset storage, wardrobe-state variants, visual similarity checks, and approval UI remain future work.
