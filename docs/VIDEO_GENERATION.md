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

The current video generation request schema and workflow bindings support a single still-image reference (`reference_image_filename`), not a video-file reference. Blender camera and character animation previews are therefore review assets only. The opt-in handoff audit validates their MP4 files and stores provenance in each prepared job, while retaining the existing approved still keyframe as the only conditioning input. No MP4 is silently converted, uploaded, or treated as a multi-frame reference. See `docs/BLENDER_THREEJS_INTEGRATION.md` for the handoff contract.


## Wan VACE video-control adapter (Blender MP4 handoff)

The ComfyUI runner supports an explicit model-specific task contract, `task: "vace-video-control"`, for Wan2.1 VACE. This is not a universal MP4 input switch: the workflow wrapper must declare its actual video-loader node and its connection to `WanVaceToVideo.control_video`. The adapter validates the declared node IDs/classes, the loader filename binding, the optional preprocessing node, and the final conditioning connection before queueing a job.

A VACE wrapper adds this contract alongside the real API-format workflow exported from the installed ComfyUI workflow. Replace the node IDs and loader class with those in your exported graph:

```json
{
  "task": "vace-video-control",
  "model_name": "Wan2.1 VACE 1.3B",
  "bindings": {
    "prompt": "12.inputs.text",
    "control_video_filename": "73.inputs.video"
  },
  "video_control": {
    "loader": {
      "node_id": "73",
      "node_class": "VHS_LoadVideo",
      "filename_input": "video",
      "output_index": 0
    },
    "conditioning": {
      "node_id": "91",
      "node_class": "WanVaceToVideo",
      "input": "control_video"
    }
  }
}
```

This JSON documents the adapter contract; it is not a complete runnable ComfyUI graph. Keep the real model loaders, text conditioning, VAE, sampler, decoder and SaveVideo nodes in the exported workflow. For depth/pose/edge conditioning, add the corresponding preprocessor node and declare it as `video_control.preprocessor` with `node_id`, `node_class`, `input`, and `output_index`; the adapter verifies loader → preprocessor → VACE connectivity. The default `rgb` mode passes Blender MP4 frames as-is. Depth/pose/edge modes are rejected unless a preprocessor is declared.

Run with a completed Blender render manifest:

```bash
python -m generation.video_runner build/storyboard/shots.json \
  --backend comfyui-workflow \
  --workflow-template workflows/wan21_vace_control_api.json \
  --blender-preview-manifest build/blender/render_manifest.json \
  --blender-preview-kind camera \
  --control-video-mode rgb \
  --server http://127.0.0.1:8188 \
  --output build/vace_video_manifest.json
```

Use `--blender-preview-kind character` to select imported-GLB character animation instead. The runner checks project identity and shot IDs, selects only completed previews, validates project-relative MP4 files, and uploads them to ComfyUI's input folder before submitting the workflow. The existing still keyframe remains available as a separate optional reference if the VACE graph declares and binds it. No model weights or custom nodes are installed by this change.

**Hardware/licensing note:** VACE-1.3B is the smaller VACE variant; upstream ComfyUI documentation lists roughly 7 GB for its diffusion weights, but total runtime memory also includes text encoder, VAE, video frames, preprocessing and caches. This code does not promise that a T4 will run every VACE graph. Validate the installed graph and hardware readiness before an actual render. See the upstream [ComfyUI VACE workflow guide](https://github.com/Comfy-Org/docs/blob/main/tutorials/video/wan/vace.mdx) and [WanVaceToVideo node input reference](https://github.com/Comfy-Org/embedded-docs/blob/main/comfyui_embedded_docs/docs/WanVaceToVideo/en.md).
