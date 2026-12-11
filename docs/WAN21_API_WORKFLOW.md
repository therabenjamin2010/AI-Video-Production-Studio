# Wan2.1 T2V API workflow

The Studio now has a separate ComfyUI API-format wrapper at:

`workflows/wan2.1_t2v_1.3b_native_api.json`

It was adapted from the official Comfy workflow's API graph and uses only native node classes:
`CLIPLoader`, `VAELoader`, `UNETLoader`, `CLIPTextEncode`, `EmptyHunyuanLatentVideo`, `ModelSamplingSD3`, `KSampler`, `VAEDecode`, `CreateVideo`, and `SaveVideo`.

## Explicit Studio bindings

| Studio variable | API node input |
|---|---|
| prompt | `6.inputs.text` |
| negative_prompt | `7.inputs.text` |
| seed | `3.inputs.seed` |
| width | `40.inputs.width` |
| height | `40.inputs.height` |
| frames | `40.inputs.length` |
| fps | `49.inputs.fps` |

The initial bounded smoke-test profile is 832×480, 33 frames, 16 FPS, and 6 KSampler steps. Six steps are for testing that the graph can execute and return a video container, not for judging final visual quality. The workflow runner binds the job prompt, negative prompt, seed, dimensions, frame count and FPS.

## Validation status

The JSON structure and binding paths are authored from the official API graph. The local ComfyUI `/object_info` validator still needs to compare the graph against the exact pinned ComfyUI build. Model loading and video inference have not been tested. Do not download models or launch Kaggle yet.

## Source

Official ComfyUI Wan 2.1 workflow and API graph: https://comfy.org/hub/workflows/wan-2-1-text-to-video-105559626c80/

The official workflow uses 832×480 and explains that 81 frames at 16 FPS is approximately five seconds. This Studio smoke profile uses 33 frames (about two seconds) to bound the first inference.


## SaveVideo API input compatibility correction

The API graph now includes both `format.codec` and the optional top-level `codec` input, matching the current official ComfyUI Wan video benchmark API graph. The official benchmark encodes `SaveVideo` with `format: "auto"`, `format.codec: "auto"`, `codec: "auto"`, and a `video` link. This is a source-level schema comparison, not a live `/object_info` test.


## Current candidate template added in this iteration

A second, cleanly named candidate was added at `workflows/wan21_t2v_1_3b_api.json`, converted from the official Comfy-Org workflow_templates UI graph into flat API format and wrapped for the Studio adapter. Its default profile is 832×480, 17 frames, 16 FPS and 8 sampler steps. This shorter 17-frame profile is intended to reduce the first test's runtime; the existing 33-frame profile remains documented above and is not silently replaced.

Static unit coverage was added in `tests/test_wan_workflow_template.py` for the new file. The tests check model filenames, graph-link references, Studio bindings and use of core node classes. They do not prove compatibility with a live ComfyUI build.

The source UI graph is here: https://github.com/Comfy-Org/workflow_templates/blob/main/templates/text_to_video_wan.json. ComfyUI's API format is documented here: https://docs.comfy.org/development/api-development/workflow-api-format.

**Current status:** authored and statically testable; not yet live-schema validated, model-loaded, or executed. No model downloads or Kaggle GPU runs have been started.
