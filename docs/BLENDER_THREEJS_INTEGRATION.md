# Blender + Three.js production integration

## Architecture rule

The existing scene-to-shot production package remains the source of truth for project, scene, shot, character, timing, prompt and continuity data. The 3D integration creates a derived renderer-neutral manifest at:

`build/three-d/<project_id>/scene_manifest.json`

Blender and Three.js consume that same manifest. They must not create independent screenplay, shot, character or environment registries.

## Current implementation

1. **Manifest bridge** — `production/three_d_scene_bridge.py` derives a shared 3D manifest from the existing `production_package.json`.
2. **GLB registry** — register an existing Blender-exported GLB through the Studio dashboard using its project-relative file path, asset ID and optional scene/shot IDs. The API validates the file header, project/scene/shot identity and path containment, then updates `build/three-d/<project_id>/assets.json`. Only `asset_type: "3d_scene"` records with `status: "available"` or `"approved"` are included. Manual registry editing remains possible.
3. **Studio API** — the authenticated `POST /api/scene-to-shot/3d-manifest` prepares the manifest; `GET /api/scene-to-shot/3d-manifest?project_id=...` reads it.
4. **Three.js workspace** — the Studio dashboard opens an embedded, mobile-friendly 3D preview. It reads the shared manifest and loads registered GLB files through the authenticated media endpoint. Three.js 0.170.0 and its GLTF/OrbitControls modules are loaded from a pinned public CDN; the browser therefore needs internet access for the viewer library. No API key or metered 3D service is used.
5. **Three.js final-shot worker** — `studio_ui/static/threejs_render_worker.html` is the pinned Three.js 0.170.0 WebGL shot renderer. `engines/threejs_worker.py` validates selected shots and project-local GLB assets, launches the renderer in Playwright Chromium, captures a WebM from the WebGL canvas, and uses the host's existing ffmpeg executable to produce assembly-compatible H.264 MP4. It can render camera-only static/dolly/orbit moves and simple procedural motion-graphics shots; it does not synthesize character performances or create physical simulations.
6. **Blender worker** — `engines/blender_worker.py` validates the manifest, GLB files and local Blender availability before preparing a headless command. `engines/blender_render_references.py` imports GLB assets, establishes a basic studio lighting rig and renders one still reference frame per shot. An opt-in camera-motion preview switch additionally renders PNG keyframes for supported dolly plans. A separate opt-in camera-animation preview switch renders a short MP4 camera-only dolly preview. A third opt-in switch renders existing imported GLB armature actions to a separate MP4 preview when present.

## Three-engine automatic shot routing

The resource planner now assigns each shot to one of three engines using structured capability hints and the validated project asset registry:

- **Blender:** precise 3D geometry, physical interactions and rigged character motion. These advanced requirements take precedence over lightweight rendering hints.
- **Three.js:** repeatable camera moves, lightweight 3D, motion graphics and real-time 3D environments. A registered GLB may set `preferred_engine: "threejs"` to select this renderer for reusable-asset shots.
- **Wan:** the default for shots without a structured 3D requirement or approved reusable 3D asset.

The hybrid executor dispatches Three.js shots through `engines/threejs_worker.py` and merges their MP4 outputs into the same video manifest as Blender and Wan shots. A `threejs_runtime_preflight` workflow stage runs after shot routing and before video-generation approval; it checks Playwright, the Chromium executable, ffmpeg and the `libx264` encoder without installing or downloading anything. It skips projects with no Three.js shots and mock-only plans. Three.js rendering requires Playwright with its Chromium browser, WebGL support, network access to the pinned jsDelivr Three.js modules, and ffmpeg on the rendering host. The worker uses a conservative shared-accelerator schedule by default; cross-engine concurrency remains disabled until separate devices are measured and explicitly enabled.

The Three.js renderer is a genuine browser-WebGL video path, not merely the interactive scene viewer. It currently supports GLB scene assets, a basic lighting rig, imported GLB animation clips, static/dolly/orbit camera motion and animated procedural motion-graphics fallback. Its guarded output profile is capped at 1920×1080, 30 fps and 60 seconds per shot. It does not yet replace Blender for complex physics, precise geometry, advanced rigged animation or high-end offline rendering. No browser, package, model or asset is downloaded automatically by the worker.

## Operator sequence

1. Build or load the project's scene-to-shot production package in the Studio.
2. Select **Prepare shared 3D scene manifest and open preview**.
3. Register each existing GLB file using the **Register existing GLB asset** controls. Supply a unique asset ID and a project-relative path; scene/shot IDs are optional but improve matching.
4. Use **Check Blender readiness**. The worker does not install Blender or download assets.
5. After checking the selected scene and assets, explicitly choose **Render approved 3D reference stills** and confirm the render. Camera-motion preview PNGs are optional and can be enabled with `render_camera_motion_previews: true` (CLI: `--motion-previews`); they add start/mid/end renders for dolly plans. A separate camera-animation MP4 preview is opt-in via `render_camera_animation_preview: true` (CLI: `--camera-animation`). It is bounded to 0.5–60 seconds, 12–60 fps and at most 3,600 frames. Existing GLB character actions can be previewed with `render_character_animation_preview: true` (CLI: `--character-animation`); this requires an imported ARMATURE object with an assigned action or NLA action. If none exists, the report says `not_available` and no character-motion clip is created.
6. Review the PNG stills under `build/three-d/<project_id>/renders/` and the accompanying `render_manifest.json`.

The CLI can also prepare a render without executing it:

```bash
python -m engines.blender_worker --root . --project-id my-film
```

To prepare optional dolly-motion PNG frames without executing a render:

```bash
python -m engines.blender_worker --root . --project-id my-film --motion-previews
```

To prepare an optional continuous camera-only MP4 preview without executing it:

```bash
python -m engines.blender_worker --root . --project-id my-film --camera-animation
```

To prepare a preview of imported GLB character animation actions:

```bash
python -m engines.blender_worker --root . --project-id my-film --character-animation
```

Execution requires both explicit flags. If camera-motion previews were requested, their PNG keyframes are rendered only as part of this explicitly approved execution:

```bash
python -m engines.blender_worker --root . --project-id my-film --approve --execute
```

## Important boundaries

- Manifest preparation does not start AI generation or Blender rendering.
- Blender rendering is local/headless and requires Blender to be installed on the Studio rendering host. It does not download Blender, models or textures.
- The normal Blender worker produces **reference stills**, not a finished film. When separately enabled, it can additionally produce a short MP4 camera-only dolly preview; this is a review asset, not a final shot or film. Shot plans now carry normalized camera-motion metadata: dolly moves have start/mid/end distance scales; tracking shots explicitly require a tracked subject path rather than fabricated world coordinates. Blender records this plan in its render manifest, while the existing video prompt receives the same structured intent. The optional Blender preview renderer applies the dolly distance scales and renders separate start/mid/end PNGs. These are review frames, not a continuous animation or finished video. Tracking remains deferred until subject-motion data exists. The primary approved still continues to feed existing image-to-video adapters. Separately, the ComfyUI Wan2.1 VACE control-video adapter can consume an approved Blender MP4 preview through an explicit video workflow: LoadVideo → GetVideoComponents → WanVaceToVideo.control_video. The selected VACE workflow must declare and pass validation for this exact route; ordinary image-to-video templates continue to treat MP4 previews as review-only. The camera MP4 preview animates the camera only and its temporary camera keyframes are cleared before any other preview. The optional character MP4 uses a reset static camera and only actions already attached to imported GLB armatures; it does not create, retarget, or modify character animation. Assets without a detected action remain static and are reported as unavailable. Rigged character animation, motion transfer and final video rendering inside Blender remain later stages.
- Three.js now provides both the interactive browser preview and a separate browser-WebGL final-shot renderer. It complements rather than replaces Blender's offline renderer; advanced geometry, physical simulation and complex rigged animation remain Blender responsibilities.
- No C++ layer is introduced until profiling proves a performance bottleneck.
- No merge, deployment, paid compute, GPU job or model download is part of this integration.

## Cross-engine Scene Continuity QC Gate

`quality.scene_continuity_qc` runs after clip localization and technical `ffprobe` QC, and before the human video-approval gate. It recomputes the expected continuity context from the canonical storyboard and rejects stale/tampered continuity manifests. It checks:

- Exactly one render request per storyboard shot and a corresponding successful result.
- Scene/shot identity, expected duration, output dimensions and frame rate against the approved plan.
- Per-shot continuity fingerprint, character IDs, environment ID, lighting, visual style and palette.
- Ordered previous/next shot links and shared scene locks at every within-scene shot boundary.
- Technical QC status for each localized clip.
- Optional evidence reports joined by job ID/shot ID: temporal motion diagnostics, sampled-frame reference similarity, face appearance, wardrobe/environment region comparison, and observed-entity film continuity.

The report is `build/scene_continuity_qc_report.json`. It records per-shot checks, scene-boundary checks, coverage gaps, configured/unconfigured visual analyzers, and a top-level `pass` / `review` / `blocked` decision. Missing shots, failed renders, stale locks, or technical QC failures block readiness. Unconfigured pixel-analysis checks remain explicitly unverified and keep the report at review; the human video-approval stage receives this report and must still approve before final assembly.

Optional analyzers are wired when configured in project settings: `enable_temporal_qc`, `video_understanding_checkpoint`, face-identity detector/embedder settings, character detection inputs, and precomputed `region_consistency_report` / `film_continuity_report` paths. Region checks can also run directly from `region_consistency_input` plus a local `region_feature_provider_module` (factory defaults to `create_provider`); film-state checks can run from `film_continuity_input`. A broad OpenCLIP similarity score is not treated as proof of identity or wardrobe. Face, wardrobe, hairstyle, prop, environment and lighting comparisons require the corresponding local analyzer and approved reference material. No model weights are downloaded automatically.

The deterministic gate verifies the metadata and shot-boundary contract; it does not pretend to recognize faces, clothing or lighting from pixels when no analyzer is configured. Intentional cuts and creative differences still require human judgement.

## Shared Scene Continuity Controller

`production.scene_continuity` builds the renderer-neutral `scene_continuity_manifest.json` from the canonical storyboard before creative/video approval. It groups shots by scene and derives:

- A stable scene fingerprint covering the scene's character IDs, single environment/location identity, lighting lock, visual style, colour palette, output dimensions, frame rate, ordered shot IDs and aggregate duration.
- A per-shot context with the same scene locks, the shot's camera instructions and duration, shot index/count, and explicit previous/next shot IDs.
- Validation for duplicate IDs, missing scene/shot identities, invalid durations, cross-project shots, conflicting environment IDs, and conflicting scene-wide style/lighting/palette declarations.

The workflow includes this manifest in the creative approval dependency and the video-generation approval fingerprint. The hybrid executor recomputes the expected context from the current storyboard and rejects an approved manifest if any scene or shot context differs. It then attaches the same context to Blender and Three.js shot manifests and to Wan shot requests. Wan prompts receive the continuity fingerprint, character/environment IDs, lighting/style/palette locks, camera context and adjacent-shot references. The shared context is retained in the hybrid output manifest.

This is a continuity contract and metadata/conditioning improvement, not a guarantee of pixel-identical output. Wan is generative and may vary identity or geometry despite reference conditioning. Blender and Three.js can honor native scene/camera/asset metadata only where their worker supports it. The current technical video QC does not inspect sampled frames for identity, wardrobe, lighting or motion continuity; such visual QC remains explicitly unverified until rendered frames are analyzed.

## Continuity and safety

- Every 3D asset is project-relative and must resolve inside the Studio root.
- Only GLB 2.0 assets marked available or approved enter the shared manifest.
- The shared manifest retains scene IDs, shot IDs, character IDs, reference IDs, timing, resolution and prompt data from the existing production package.
- Human review remains required before rendered reference frames are used for downstream generation.


## Blender animation preview handoff to video generation

Blender camera-animation and imported-character-animation MP4 previews can be attached to the shot-video preparation audit with the explicit request fields `use_blender_previews_as_reference: true` and `blender_preview_manifest_path` (a project-relative path to the renderer's `render_manifest.json`). The handoff validates project identity, shot IDs, project confinement, MP4 signature, file size and rendered status, then records each preview in the generation job's shot metadata.

**Current adapter compatibility is still-image only.** The ComfyUI workflow binder exposes `reference_image_filename` and validates image-to-video conditioning through a `LoadImage` node; the SVD XT adapter also requires a local still image. Neither current adapter accepts an MP4 reference or a sequence of reference frames. Consequently these Blender MP4s are marked `review_only_unsupported_video_reference`; they are not uploaded, passed into a workflow, or used to replace the transferred shot keyframe. The existing still-image conditioning and individual generation approval remain unchanged. A future video-reference adapter must declare and validate its own model-specific video input contract before these previews can be used as conditioning.


## Shot-scoped QC repair planning

After `scene_continuity_qc`, the workflow runs `quality.shot_repair_planner` and writes `build/shot_repair_plan.json`. It maps explicit QC findings to conservative shot-level actions (technical rerun, approved-reference refresh, timing/profile correction, or motion/continuity instruction correction). It carries forward the original job ID, selected engine and output URI, preserves the original clip, and explicitly marks neighboring shots as untouched.

The planner is advisory only: `execution_authorized` is always false and human approval is required. It never invokes Blender, Three.js, Wan, ComfyUI, a GPU, or a render process. Findings that cannot safely be repaired from existing evidence (for example ambiguous request mapping or scene-ID mismatch) are routed to manual intervention. Attempts are bounded by `shot_repair_max_attempts` (default 2, permitted 1–5); prior attempt counts can be supplied to the planner as a repair-history document. A later, separately approved executor must create a versioned replacement output and preserve the original. The current implementation does not claim to automatically detect visual defects without configured analyzers.


## Fingerprint-gated shot repair execution

The separate operator command `python -m production.shot_repair_executor` executes approved repairs through the existing hybrid workers. It is intentionally **not** an automatic workflow stage. It requires all of the following:

- An approval JSON document with `approved: true`, the exact `repair_plan_fingerprint`, and an explicit `approved_shot_ids` list.
- A repair plan whose selected shots are still `awaiting_human_approval`, have no blockers, and preserve originals.
- The unchanged source video manifest, storyboard, and resource plan. The source job ID, engine route, and original output URI are rechecked to reject stale approvals.
- The separate CLI `--execute` flag. Without it, the command exits without launching a worker.

Only the approved shot IDs are passed to the existing hybrid executor. The resource schedule is reduced to those shots and their own dependencies; neighboring shots are not scheduled. The original video manifest is read-only. A new replacement manifest is written to a new destination, in original storyboard order, with the replaced source request/result retained under `replaced_versions`. A failed repair does not publish a replacement manifest. Choose a fresh output directory and manifest path for every attempt.

Blender and Three.js repairs require the existing project-local 3D scene manifest; Wan repairs use the existing ComfyUI workflow and approved reference inputs. The current storyboard shot carries its continuity context into the repair. This executor does not invent missing approved references or assets, and it does not make visual analyzers available where none are configured. The replacement must go through the normal technical and scene-continuity QC stages before final assembly. No GPU or render job is started by the normal workflow or by creating a repair plan.

The executor also maintains `build/shot_repair_history.json` (override with `--repair-history`). It records an attempt before starting a worker, so failed render attempts count toward the per-shot cap. Reusing an old plan after an attempt is rejected; regenerate the plan against the latest history and obtain a fresh fingerprint-bound approval for the next attempt.
