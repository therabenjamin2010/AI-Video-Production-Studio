# Shot-level video generation

The Visual Production Engine now creates one reproducible video job per storyboard shot and provides two execution modes:

- `mock`: validates prompts, timing, dimensions, frame count and references. It creates no media and marks every result `simulated`.
- `comfyui-workflow`: submits a user-supplied ComfyUI **API workflow** to a running local ComfyUI server, polls its history, and captures generated video/GIF/image output metadata.

## 1. Build the storyboard

Run the existing screenplay pipeline first:

```bash
python -m storyboard.pipeline screenplay.fountain --project-id my-film --output-dir build/storyboard
```

## 2. Validate the shot jobs without a GPU

```bash
python -m generation.video_runner build/storyboard/shots.json --backend mock --output build/video_manifest.json
```

Each shot produces a job with project/scene/shot IDs, the video prompt, negative prompt, duration, resolution, FPS, frame count, seed and continuity references. Camera size, angle and movement are appended to the prompt. A reference map can connect a character ID to an approved image filename in ComfyUI's input folder:

```json
{
  "mara-mechanic": "mara-approved.png",
  "old-workshop": "workshop-approved.png"
}
```

Pass it with `--reference-map reference-map.json`. The reference image is exposed as a workflow binding; the chosen workflow must contain a compatible image-conditioning node.

## 3. Connect a real ComfyUI video workflow

ComfyUI supports multiple video model workflows, but their node graphs and required custom nodes differ. This adapter therefore does not hard-code one supposedly universal Wan/LTX/Hunyuan workflow. Export a ComfyUI **API-format** workflow JSON and create a small wrapper JSON with the workflow plus explicit dotted-path bindings.

Example wrapper (replace node IDs/paths with those in your exported workflow):

```json
{
  "model_name": "your-installed-video-model",
  "workflow": {
    "12": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["1", 1]}},
    "24": {"class_type": "SomeVideoSampler", "inputs": {"seed": 0, "width": 832, "height": 480, "length": 120, "fps": 24}}
  },
  "bindings": {
    "prompt": "12.inputs.text",
    "seed": "24.inputs.seed",
    "width": "24.inputs.width",
    "height": "24.inputs.height",
    "frames": "24.inputs.length",
    "fps": "24.inputs.fps"
  }
}
```

Run the real backend:

```bash
python -m generation.video_runner build/storyboard/shots.json \
  --backend comfyui-workflow \
  --workflow-template my-video-workflow.json \
  --server http://127.0.0.1:8188 \
  --reference-map reference-map.json \
  --output build/video_manifest.json
```

Supported binding variables: `prompt`, `negative_prompt`, `seed`, `width`, `height`, `fps`, `duration_seconds`, `frames`, and `reference_image_filename`. Only variables explicitly listed in `bindings` are written into the copied workflow. Missing node paths and unknown variables fail before submission. The workflow should expose the appropriate video output node; the adapter checks ComfyUI history for video, GIF or image output records.

## Important limitations

- A workflow template is specific to the model, ComfyUI version and installed custom nodes. The example node class is illustrative, not a built-in universal video node.
- The reference map supplies a filename; it does not automatically make every model use that image. Add the correct image-conditioning node and bind `reference_image_filename` to its input.
- Character/environment IDs and reference asset IDs remain attached to every job. Consistency is only as strong as the selected model/workflow and its conditioning; this is not automated face recognition or a guarantee of identity.
- The video adapter records the ComfyUI output URI. To make clips available for local QC and FFmpeg assembly, run the included localization bridge after generation:

```bash
python -m generation.video_asset_bridge build/video_manifest.json \
  --server http://127.0.0.1:8188 \
  --output-dir build/video_assets \
  --output-manifest build/video_manifest_local.json
```

The bridge downloads successful ComfyUI outputs from the configured server origin, records local file paths and byte sizes, and preserves the original source URI. It does not score visual quality, perform frame interpolation, or assemble clips into a finished film.
- Models and custom nodes are not bundled. Check each model and node package license and run inference on hardware you control. GitHub Actions tests use mocks; they do not download models or claim to have rendered footage.


## 2A. Generate a still keyframe for every shot

Before generating motion, create a still visual anchor for each shot. This gives the director a frame to review and can provide an image reference to a compatible video workflow.

Offline validation:

```bash
python -m generation.shot_image_runner build/storyboard/shots.json \
  --backend mock --output build/keyframe_manifest.json
```

Real still-image generation through the existing ComfyUI image adapter:

```bash
python -m generation.shot_image_runner build/storyboard/shots.json \
  --backend comfyui --server http://127.0.0.1:8188 \
  --checkpoint YOUR_IMAGE_MODEL.safetensors \
  --reference-map reference-map.json --output build/keyframe_manifest.json
```

The keyframe runner carries shot prompts, negative prompts, camera composition, linked reference asset IDs and an optional approved character/location reference filename into the existing image-generation adapter. It produces one planned image request per shot. The keyframe and video manifests remain separate so still-frame review can happen before expensive video inference.


## Blender MP4 preview compatibility

The existing image-to-video adapters remain image-only. The separate Wan VACE adapter accepts a Blender MP4 through the declared VACE video-control graph; it does not change or reinterpret the existing still-image handoff. The VACE graph extracts IMAGE frames from the loaded VIDEO before connecting them to `WanVaceToVideo.control_video`.


## Wan VACE video-control adapter (Blender MP4 handoff)

A complete local ComfyUI API-format template is available at `workflows/wan2.1_vace_1.3b_control_api.json`, based on ComfyUI's native Wan2.1 VACE node contracts and the smaller 1.3B checkpoint.

**Actual conditioning path:** `LoadVideo.file` (VIDEO) → `GetVideoComponents.video` (IMAGE frames) → `WanVaceToVideo.control_video` (IMAGE). This conversion is required: `WanVaceToVideo` does not accept a VIDEO object directly. The validator checks every hop, the loader filename binding, and the final VACE input before submission.

The template uses the 1.3B diffusion model, fp8 UMT5 text encoder, Wan VAE, 480p output, 16 fps and a maximum of 33 frames per clip. Balanced and Maximum sampling use 12 and 20 steps respectively; these profiles are provisional and not benchmarked on the Studio runtime.

Run with a completed Blender render manifest:

```bash
python -m generation.video_runner build/storyboard/shots.json \
  --backend comfyui-workflow \
  --workflow-template workflows/wan2.1_vace_1.3b_control_api.json \
  --blender-preview-manifest build/three-d/PROJECT_ID/renders/render_manifest.json \
  --blender-preview-kind camera \
  --control-video-mode rgb \
  --server http://127.0.0.1:8188 \
  --output build/vace_video_manifest.json
```

Use `--blender-preview-kind character` for an imported-GLB character animation preview. The runner matches project and shot identity, accepts only completed MP4 files inside the project, and uploads the clip to ComfyUI's input folder before queuing the job. The existing still-image conditioning path remains unchanged.

**Deployment boundary:** the adapter uses self-hosted ComfyUI's standard `POST /upload/image` input upload route for MP4. Comfy Cloud's video asset catalog may require a different upload/registration mechanism, so Cloud compatibility is not claimed. The workflow is structurally validated but has not been executed. No model weights, custom nodes or runtime packages were downloaded or installed.

The 1.3B diffusion checkpoint is listed upstream at approximately 7 GB and supports 480p only. That is the diffusion file size, not total runtime memory; text encoder, VAE, video frames, preprocessing and caches add overhead. This code does not promise that a T4 can execute the workflow. Verify model availability and runtime readiness before an explicitly approved GPU test. See the upstream [ComfyUI VACE workflow guide](https://github.com/Comfy-Org/docs/blob/main/tutorials/video/wan/vace.mdx), [LoadVideo node reference](https://docs.comfy.org/built-in-nodes/LoadVideo), and [WanVaceToVideo node implementation](https://github.com/Comfy-Org/ComfyUI/blob/master/comfy_extras/nodes_wan.py).


## Optional Depth Anything 3 conditioning

For geometry-aware Blender MP4 control, use the separate API template
`workflows/wan2.1_vace_1.3b_depth_control_api.json`. It keeps the same video loader and VACE sampler, but inserts the ComfyUI built-in Depth Anything 3 sequence:

`LoadVideo → GetVideoComponents → DA3Inference (mono) → DA3Render (depth) → WanVaceToVideo.control_video`.

The preprocessor chain is explicitly declared and validated hop by hop. The depth render is normalized greyscale IMAGE frames, not a second video file. The default checkpoint is `depth_anything_3_small.safetensors` in ComfyUI's `models/geometry_estimation` directory. Small is selected as a lower-footprint starting point; no quality or VRAM benchmark is claimed. The DA3 nodes/checkpoint are checked only when this depth template is selected.

This template requires a recent ComfyUI build that exposes `LoadDA3Model`, `DA3Inference`, and `DA3Render`. Older stable builds may not include them; update ComfyUI using its supported updater before using this template. The read-only preflight checks their presence and the selected checkpoint, but cannot prove that the model will load or fit in available VRAM.

Run the depth template through the same runner and manifest handoff:

```bash
python -m generation.video_runner build/storyboard/shots.json \
  --backend comfyui-workflow \
  --workflow-template workflows/wan2.1_vace_1.3b_depth_control_api.json \
  --blender-preview-manifest build/three-d/PROJECT_ID/renders/render_manifest.json \
  --blender-preview-kind camera \
  --control-video-mode depth \
  --server http://127.0.0.1:8188 \
  --output build/vace_depth_video_manifest.json
```

No DA3 checkpoint is downloaded by the project. The graph is structurally validated and mocked in CI only; live ComfyUI node compatibility, model loading, memory use and generated output remain unverified.

## Read-only VACE runtime preflight

Before attempting generation, inspect the self-hosted ComfyUI host without uploading files or queueing work:

```bash
python -m generation.vace_preflight \
  --server http://127.0.0.1:8188 \
  --template workflows/wan2.1_vace_1.3b_control_api.json \
  --output build/vace_preflight.json
```

The preflight uses GET-only requests to inspect `/system_stats`, `/object_info`, and the diffusion-model, text-encoder and VAE model catalogs. It verifies the workflow's node classes and declared input names against the server's node registry, checks for the three required model filenames, and reports visible GPU memory information. It does not infer a safe memory threshold or claim that weights can be loaded.

The MP4 upload route is deliberately **not** tested by this command because that requires transmitting a real file. A later, separately approved smoke test can upload a tiny sample without queuing a generation. A successful preflight is necessary but not sufficient for a generation run.


## Read-only end-to-end resource planning

Build an advisory plan before running a multi-shot production:

```bash
python -m production.resource_planner build/storyboard/shots.json \
  --backend comfyui-workflow \
  --width 832 --height 480 --fps 24 \
  --output build/resource_plan.json
```

When explicitly planning a Blender-controlled VACE path, add `--include-blender-reference-stills --control-video-mode depth --blender-preview-kind camera`. A control-video mode without explicit Blender opt-in is rejected. The planner emits Blender reference and control-preview tasks only when requested; otherwise it describes video generation and encode/QC without inventing Blender work. It records exact output frame and pixel counts for the selected video profile.

This is a read-only planning layer, not a second execution queue. It never submits ComfyUI prompts, starts Blender, reserves a GPU, or downloads models. GPU inference defaults to one active task; Blender rendering is separately serialized because its device assignment is not yet known; CPU encoding defaults to bounded parallelism. ComfyUI continues to own its internal prompt queue.

VRAM, RAM, disk, model loadability, and runtime duration remain unknown until measured on the actual worker. Frame/pixel counts are workload measures, not memory or timing predictions. Keep Blender and inference serialized until it is confirmed whether they share a physical GPU.


## Integrated workflow generation approval

For real `comfyui-workflow` projects, the integrated workflow now creates `build/resource_plan.json` after storyboard planning and requires a separate `video_generation_approval` stage before `video_clips` can run. The default approval record is `approvals/video-generation.json`; it can be changed with `video_generation_approval_file` in `studio-project.json`.

Use the existing Studio workflow stage approval control after reviewing the resource plan and shot visual-QC report. The approval record must contain `"approved": true`; the Studio approval action also stores SHA-256 fingerprints of the resource plan and shot visual-QC report. If either reviewed file changes, the approval becomes stale and the stage returns to `awaiting_approval`. The normal workflow runner then proceeds through the existing dependency-aware orchestrator. This pre-generation approval is distinct from the existing post-generation `video_approval` gate, which still controls review and assembly.

For projects using a Blender MP4 control preview, enable the handoff explicitly in `studio-project.json`:

```json
{
  "backends": {"image": "comfyui", "video": "comfyui-workflow"},
  "image_checkpoint": "YOUR_IMAGE_CHECKPOINT.safetensors",
  "video_workflow_template": "workflows/wan2.1_vace_1.3b_depth_control_api.json",
  "blender_preview_manifest": "build/three-d/PROJECT_ID/renders/render_manifest.json",
  "blender_preview_kind": "camera",
  "control_video_mode": "depth"
}
```

The integrated workflow then adds an advisory Blender/control/depth task plan and a separate `blender_preview_approval` gate. That gate requires the supplied render manifest and storyboard to exist, and stores SHA-256 fingerprints of both. The real video-generation approval additionally fingerprints the render manifest, resource plan and shot visual-QC report. A changed preview manifest therefore invalidates both relevant approvals and requires review again. The `video_clips` stage passes the same manifest, preview kind and conditioning mode to the existing `generation.video_runner`; no parallel scheduler or Blender executor is introduced. The Blender render manifest must already have been produced and reviewed—the integrated workflow does not create it. The video runner uses the shared Blender handoff validator to check the manifest type and project identity, reject duplicate shot entries and path traversal, verify that the selected preview exists and is a valid MP4 (including its `ftyp` signature), and confirm the selected VACE workflow contract before building per-shot control-video requests. It validates only the selected camera or character preview kind, so an unrelated unselected preview does not block the handoff. The handoff is disabled unless `blender_preview_manifest` is explicitly configured, and then requires a readable VACE task template. Use `blender_preview_kind` `camera` or `character`, and `control_video_mode` `rgb`, `depth`, `pose` or `edge`.

Mock video workflows do not require this real-generation approval gate. This change reuses the existing orchestrator and dashboard approval path; it does not add a parallel job queue or override ComfyUI's own queue.
