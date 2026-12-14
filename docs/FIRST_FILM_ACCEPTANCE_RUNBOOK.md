# First-film production and acceptance runbook

This is the operational path for taking one screenplay through real local generation, review, assembly and release readiness. It consolidates the current Studio workflow. It does not assume that GitHub Actions can run AI models: all real inference and final rendering happen on a machine you control with the required models and tools installed.

## 1. Choose the production machine

Use a Windows, Linux or macOS computer with Python 3.11+, FFmpeg and FFprobe. A supported local ComfyUI installation and compatible model weights are required for image/video generation. Video models can require substantial GPU VRAM, RAM and disk space; check the selected model's own requirements before downloading it.

The browser dashboard can be opened from another device through a private forwarded port. That does not move model inference to the phone. Android can operate the dashboard, but a phone-only setup is not a practical substitute for the GPU/compute machine required by the chosen local models. For a hosted GPU computer operated from Android, follow the [Remote GPU Deployment Guide](REMOTE_GPU_DEPLOYMENT.md); run the Studio and ComfyUI together on that GPU machine rather than treating a Codespace as the inference host.

Start the dashboard from the repository root:

```bash
python -m studio_ui.server
```

Open `http://127.0.0.1:8765` on that machine. For remote browser access, follow [Browser Control Panel](BROWSER_CONTROL_PANEL.md); keep the forwarded port private and the access token secret.

## 2. Verify the local tools and models

1. Install and start ComfyUI on the production machine.
2. Install only model weights and custom nodes whose licenses and compatibility you have checked.
3. In the dashboard, open **Local model and hardware resource manager** and scan the configured model folders.
4. Confirm the exact image checkpoint and video model filenames appear in the inventory.
5. Run the ComfyUI connection and image smoke tests. For video, validate the exact API workflow, model selector and workflow/model smoke test.
6. Treat a workflow as ready only when the readiness panel confirms the exact workflow/model combination. Editing the workflow invalidates its previous hash-bound smoke-test evidence.
7. If using Piper, select an inventoried voice model and run its local voice smoke test.

The scanner is metadata-only; it does not download, load or execute every model. A passed smoke test proves a small technical request completed, not that the model is suitable for a full film.

References: [ComfyUI setup](COMFYUI_SETUP.md), [local resource manager](LOCAL_RESOURCE_MANAGER.md), [voice workflow](VOICE_WORKFLOW.md).

## 3. Create a small pilot screenplay

Start with a short, manageable pilot (for example, one scene and a few shots) before attempting a feature-length project. In **Automatic scene-to-shot production planner**:

- Enter a unique project ID and title.
- Paste the screenplay.
- Select the intended visual style and aspect ratio.
- Set frame rate and shots per scene.
- Build the package and inspect the scene breakdown, character/environment bibles, visual references, shot prompts, dialogue requests, timeline and audio cue plan.

Correct parser mistakes and fill in character appearance, wardrobe, location design and props before generating. The parser and planner are deterministic planning tools; they do not invent or validate the creative truth of your screenplay. Keep reference descriptions stable across the project.

## 4. Prepare and generate media

Use **Prepare this package for the generation launcher** to prepare jobs for the selected shots.

- Choose image, video or both.
- Enter exact model paths from the resource inventory.
- For video, select the validated workflow template and exact smoke-tested model.
- Use a fresh job ID prefix for each preparation attempt.
- Review the per-shot queue and resolve any validation failures.

Then open **Unified generation launcher**. Inspect each job's prompt, dimensions, duration, frame rate, model and workflow. A named reviewer must approve each job individually; execution is a separate action. Wait for the output to be localized into the project. A job record marked complete is not a substitute for inspecting the generated image or clip.

Before accepting generated video clips, run the technical QC report. For a production-resolution gate, configure the minimum dimensions to match the intended pipeline and enable strict rejection. Example for a minimum 832x480 source clip:

```bash
python -m quality.video_qc build/video_manifest.json \
  --base-dir . \
  --min-width 832 --min-height 480 \
  --strict-resolution \
  --output build/video_qc_report.json
```

Without `--strict-resolution`, below-minimum resolution is a review warning; with it, below-minimum resolution is an error. This checks stream metadata only. It cannot detect smeared subjects, bad anatomy, incorrect objects, weak motion, or poor cinematography; watch every clip and inspect representative frames before acceptance.

Do not expect the mock backend or CI to create production footage. Mock jobs are for testing wiring only.

## 5. Cast voices and prepare sound

For each speaking character, audition and approve one persistent synthetic voice profile. Use the same approved voice ID and model settings across all scenes. Do not synthesize dialogue with draft/unapproved profiles.

Run the Piper smoke test before producing dialogue. Generate dialogue audio, inspect pronunciation and pacing, and review the dialogue timeline for scene/shot placement. Add only music, ambience and effects that you have the rights to use. The audio cue plan is a plan; it does not itself create sound assets.

References: [voice workflow](VOICE_WORKFLOW.md), [voice synthesis](VOICE_SYNTHESIS.md), [audio timeline](AUDIO_TIMELINE.md).

### Draft audio while AI audio models are unavailable

If MOSS-SoundEffect or ACE-Step is unavailable, the project can still create temporary procedural WAV drafts without downloading weights:

```bash
python -m audio.generative build/sound_design_plan.json \
  --backend procedural \
  --music-backend procedural \
  --output-dir build/generated_audio \
  --output-plan build/generated_sound_design_plan.json \
  --seed 42
```

For the integrated project-package route, use `prepare_audio_package()` and `generate_audio_package(..., backend_name="procedural", music_backend_name="procedural")`. This creates real WAV files and refreshes the scene-synchronized audio timeline. The sounds are deterministic synthesis drafts—not AI-generated recordings or a finished soundtrack. Listen to and replace/approve every asset before release. See [Procedural Audio Fallback](PROCEDURAL_AUDIO_FALLBACK.md).

## 6. Assemble and watch the film

When the required shot jobs are complete, open **Automatic media-to-film assembly**:

1. Build an assembly plan and inspect shot order, duration, aspect ratio and media references.
2. Choose whether missing video shots should remain absent or use generated stills as placeholders.
3. Add configured dialogue/audio, music, ambience, SFX and subtitles where available.
4. Resolve missing or incorrect media before rendering.
5. Prepare a one-use render approval with a named reviewer.
6. Render the approved plan.

For a direct two-or-more-clip assembly check outside the full scene-to-shot planner, use the independent-shot assembler:

```bash
python scripts/assemble_independent_wan_shots.py \
  --shot build/shot-001.mp4 \
  --shot build/shot-002.mp4 \
  --duration 3 \
  --output build/independent_two_shot_master.mp4
```

Each input must be a readable video and have a unique SHA-256 hash. The assembler uses only the actual available duration of each source clip (up to the requested maximum); it never loops a short clip to pad the timeline. Two distinct source files are necessary but not sufficient for a good film: inspect their visual content, order, continuity and transition before accepting the master.

The Studio creates a separate assembled master and a post-render technical/continuity report. A missing visual continuity observation deliberately leaves the report in review rather than claiming visual identity consistency. Watch the actual rendered film; technical metadata checks cannot judge storytelling, visual quality, identity drift, lip-sync or subjective sound quality.

## 7. Review, correct and reassemble only what needs work

In **Unified final-film review workspace**, load the project, play the film and inspect every shot. Record a decision and notes for each shot, then save the complete review with a named reviewer.

If a shot needs correction:
1. Build the final-film correction handoff.
2. Prepare the appropriate image/video retry jobs.
3. Approve and execute retries separately in the generation launcher.
4. Run automated technical correction verification.
5. Accept or reject each eligible candidate with a named human reviewer.
6. Prepare a new, uniquely named assembly revision using only accepted candidates.
7. Approve and render that revision separately.
8. Load the revision ID into the review workspace and review every shot again.

The original assembly plan and film remain unchanged. A retry candidate never silently replaces the original footage.

Reference: [shot replacement and revision reassembly](SHOT_REPLACEMENT_AND_REVISION_REASSEMBLY.md).

## 8. Run delivery QC and release readiness

Open **Production delivery configuration manager**. Configure the project ID/title, required delivery roles, export profiles, audio/subtitle sources and truthful source/model/license metadata. If releasing a revision, set its exact **Selected assembly revision ID** and set **Reviewed master film path** to:

`build/scene-to-shot/<project_id>/assembly-revisions/<revision_id>/final_film.mp4`

Run the delivery controller, resolve every missing asset and warning, and load the generated delivery QC report. Verify that all required files exist, hashes match, exports have the requested dimensions/frame rate, audio/subtitles pass their structural checks, and the selected film revision has its own passed assembly QC and signed final-film review.

Only then use **Final release approval gate**. A named reviewer prepares and separately confirms the one-use approval. This records local release readiness; it does not upload or publish to YouTube or any other platform.

Reference: [delivery and provenance](DELIVERY_AND_PROVENANCE.md).

## Acceptance checklist

A pilot is accepted only after all applicable items below are true:

- [ ] Local ComfyUI image smoke test passes with the intended checkpoint.
- [ ] Exact video workflow/model validation and video smoke test pass, if video generation is used.
- [ ] Character/environment reference sheets and shot prompts have been reviewed.
- [ ] Every generated shot has been visually inspected.
- [ ] Each speaking character has an auditioned and approved stable voice profile.
- [ ] Dialogue, music, ambience and SFX have been listened to in the assembled mix.
- [ ] The rendered master has been watched from beginning to end.
- [ ] Every shot has a saved human review decision.
- [ ] Any corrections have been technically verified, human-accepted and rendered as a separate revision.
- [ ] The selected master, exports, audio, subtitles, provenance and QC assets match the configured required roles.
- [ ] The final delivery QC and selected revision's assembly QC both pass.
- [ ] The final release approval is confirmed by a named reviewer.

## What CI does and does not prove

GitHub Actions runs the automated test suite with synthetic fixtures and mocked external engines. It checks code paths, schemas, validation, hash binding, approval consumption, API behavior and browser JavaScript syntax. It does not download model weights, run ComfyUI/Piper inference, render a real film, evaluate visual identity, listen to audio or certify licensing. Those are local production acceptance tasks.

## Verified lightweight media pipeline check (2026-12-11)

The GitHub Actions workflow [Lightweight media pipeline smoke](../actions/runs/48893499816) passed using synthetic two-shot video and a synthetic audio track. It assembled a one-second master and rendered/verified these delivery profiles with FFprobe:

- Landscape: 1920×1080 at 24 fps, audio stream present.
- Portrait: 1080×1920 at 30 fps, audio stream present.
- Square: 1080×1080 at 30 fps, audio stream present.

This confirms the FFmpeg assembly/export path and structural metadata checks on a hosted CPU runner. It does not validate AI-generated source footage, visual quality, identity consistency, real dialogue/music/SFX, or production-scale rendering. The small CI artifact is a test fixture only.

## Common blockers

| Blocker | What to check |
|---|---|
| Model missing from inventory | Correct resource scan folders, file extension and exact path |
| ComfyUI connection fails | Server process, host/port, firewall and local reachability |
| Workflow readiness is blocked | API-format workflow, required nodes/inputs, model selector and exact model match |
| Video smoke test fails | Workflow compatibility, custom nodes, model files, VRAM/RAM and ComfyUI logs |
| Piper smoke test fails | Executable, matching ONNX config, voice model path and supported language |
| Generation job cannot execute | Job validation, current workflow hash, completed smoke test and unused approval |
| Assembly cannot render | Completed localized media, FFmpeg/FFprobe, safe paths and unused render approval |
| Release gate blocks | Missing required roles, stale hashes, QC warnings, incomplete shot review or revision mismatch |

Do not bypass a failed gate by editing generated approval or report files. Fix the underlying input, rebuild the affected plan/report and obtain a fresh approval.
