# Local Model and Hardware Resource Manager

The browser dashboard's **Local model and hardware resource manager** scans model folders on the machine running the studio. Configure one path per line, save the list, then choose **Scan models and hardware**.

Default scan folders are:
- `models/`
- `ComfyUI/models/`
- `voices/`

You can add other project-relative folders such as `ComfyUI/models/checkpoints`, or an absolute path to a local model directory. Relative paths are constrained to the project root. Absolute paths are accepted because the operator explicitly supplied them as scan roots. Symlinked directories and files are not followed. Scanning is capped at 5,000 supported model files.

The inventory recognizes common weight/container extensions including Safetensors, CKPT, PyTorch, GGUF, ONNX, TFLite, TensorFlow and TensorRT files. Folder names such as `checkpoints`, `loras`, `vae`, `controlnet`, `upscale_models`, `voices` and `video_models` provide classification hints. Each record includes its exact path, format, file size, modification time, likely capabilities/engine targets and an explicit `runtime_verified: false` marker.

Hardware detection reports operating system/architecture, CPU thread count, system RAM when available, FFmpeg/FFprobe paths and NVIDIA GPU model/VRAM/driver when `nvidia-smi` is installed. Other GPU vendors may not be detected by this first version.

## Files and API

- Scan configuration: `build/resource-config.json`
- Latest inventory: `build/resource-inventory.json`
- Python API: `production.resources.load_resource_config`, `save_resource_config`, `scan_resources`, `run_resource_scan`
- Dashboard API: `GET /api/resources/config`, `POST /api/resources/config`, `GET /api/resources`, `POST /api/resources/scan`

The scanner only reads filesystem metadata. It does not load model weights, download anything, install dependencies, execute arbitrary model code, or start inference. Engine compatibility is a hint based on file format and folder name; it is not proof of architecture compatibility. ComfyUI requires a compatible checkpoint, custom nodes and workflow. Piper requires a valid voice model and its matching configuration. Runtime verification and model-specific memory requirements remain future work; do not treat a discovered file as production-ready until a real local inference test succeeds.


## Model Compatibility and Hardware Advisor

Every inventory scan now includes a conservative `compatibility` section with per-model assessments and local runtime capability checks. It checks whether the Piper executable and common Python packages (PyTorch, ONNX Runtime, Diffusers, Transformers and OpenCV) are discoverable without importing those packages. It also checks whether a Piper ONNX voice has its companion `.onnx.json` file and whether a ComfyUI installation directory exists in the project root.

Possible statuses include:

- `missing_companion_config`: a Piper voice ONNX file has no adjacent matching config.
- `missing_runtime`: a basic runtime prerequisite is absent.
- `candidate_ready_for_smoke_test`: basic prerequisites were found, but the model has not been loaded or tested.
- `manual_verification_required`: architecture, workflow or adapter support must be checked by an operator.

The dashboard shows the likely engine, assessment reasons, next-step recommendations and runtime package presence. Hardware fit is deliberately reported as `unknown`: model file size is not a reliable substitute for peak inference memory, and model architecture/precision/context requirements are not inferred from filenames. The advisor does not probe arbitrary network endpoints, install packages, download weights, load models or run inference. A model-specific local smoke test remains mandatory before production use.

The inventory schema is now version `1.1.0`; compatibility data is embedded under `compatibility` in `build/resource-inventory.json`.


## Explicit Piper voice smoke test

The resource dashboard provides a **Run local Piper voice test** action for inventoried Piper ONNX voices. The operator supplies a short sentence and explicitly starts the test. The server accepts only a voice present in the latest inventory, requires its matching `.onnx.json` config and a `piper` executable on PATH, then invokes that executable with a fixed argument list and a 120-second timeout. It does not use a shell.

Generated WAV and JSON report files are written under `build/smoke-tests/`; the dashboard exposes an audio player for listening. The report verifies that Piper produced a readable, non-empty WAV and records its duration, sample rate and channel count. This is a technical smoke test only: it does not judge pronunciation, intelligibility, emotion, character fit or mix quality. Listen to and approve the voice before assigning it to a character. The current smoke-test runner supports Piper ONNX voices only; other model families remain manual until they have model-specific test adapters.


## ComfyUI image and video smoke tests

The resource dashboard can inspect a local ComfyUI server (default `http://127.0.0.1:8188`) and run explicit small inference tests:

- **Image checkpoint:** the selected file must be in an inventoried `checkpoints` folder and must appear in ComfyUI's `CheckpointLoaderSimple` checkpoint choices. The test submits one 512×512 image at four sampling steps, downloads the result into `build/smoke-tests/`, and verifies PNG/JPEG/WebP file signatures.
- **Video model:** the selected file must be inventoried under a `video_models` folder. Supply a ComfyUI **API-format workflow JSON** inside the project. Its workflow must visibly reference the selected model filename and explicitly bind the prompt, width, height, and either frame count or both duration and FPS. The test supplies a 1-second, 512×512, 8 FPS request, downloads the returned MP4/WebM/MOV/MKV and verifies a video stream with FFprobe. The workflow must use the selected model and produce a video output node; custom nodes and model-specific inputs remain the operator's responsibility.

The ComfyUI endpoint is restricted to plain HTTP loopback/localhost to avoid sending smoke-test requests to arbitrary hosts. Output downloads are restricted to the same server, known media suffixes and bounded file sizes (30 MB images, 250 MB video). These tests perform real local inference only after the operator presses the test button. They may use GPU/CPU resources and create files under `build/smoke-tests/`; video tests may take several minutes.

A successful test verifies basic execution and output-file structure only. It does not approve visual quality, motion, prompt adherence, identity continuity, audio, production resolution, or resource headroom. Review the media before using the model in a film. No model downloads, package installations or workflow creation are performed automatically.

Dashboard API: `GET /api/comfyui/inspect`, `POST /api/comfyui/image-smoke-test`, and `POST /api/comfyui/video-smoke-test`.


## ComfyUI video workflow dependency validation

Before running a video smoke test, use **Validate video workflow** in the resource manager. The validator reads the local ComfyUI `/object_info` metadata and checks every API-workflow `class_type`, required inputs, declared input names, explicit binding paths, and advertised choices for likely model-selector inputs. Missing custom-node classes are listed by node ID and class name; missing required inputs and invalid bindings are reported separately.

A clean result means the workflow's node classes and declared inputs match the current server metadata. A review result means at least one literal model-selector value was not found in the installed choices. A failed result means missing node classes, malformed nodes, required-input problems or invalid bindings were found. Model selector detection is heuristic, so inspect warnings manually.

Validation is read-only and does not submit a generation job, load a model, download media, or install custom nodes. It cannot confirm custom-node package versions, model architecture compatibility, GPU fit, node execution behavior, or final visual quality. The ComfyUI server remains restricted to HTTP loopback/localhost. API: `POST /api/comfyui/validate-workflow`.


## Model-family ComfyUI video workflow builder

The dashboard's **Model-specific video workflow builder** starts from a ComfyUI API-format workflow exported by the operator. Enter its project-relative JSON path and choose a family label (Wan, LTX-Video, HunyuanVideo or Generic). Inspect the node graph, then map Studio variables to exact node input paths. Required mappings are positive prompt, width, height, and either frame count or both duration and FPS. Negative prompt, seed and reference image filename are optional.

The builder copies the source node graph unchanged and writes a Studio template containing the explicit bindings, model-family label, optional exact model name, and editable smoke-test settings. It will not invent or silently add model-specific ComfyUI nodes. The family defaults are low-cost starting suggestions only, not authoritative model requirements. Check the exact model variant, custom-node documentation, frame limits, aspect ratio, VRAM and workflow semantics.

After building:
1. Run **Validate video workflow** against the local ComfyUI server.
2. Resolve missing nodes, inputs or model-choice warnings.
3. Run the short local video smoke test from the model inventory.
4. Review the generated clip before using the workflow for production.

The source workflow is never overwritten. Existing output templates are protected unless replacement is explicitly requested through the API. Project path traversal and oversized workflow files are rejected.

Dashboard APIs: `GET /api/comfyui/workflow-nodes?path=...`, `POST /api/comfyui/build-workflow-template`, and `POST /api/comfyui/validate-workflow`.

This is a workflow-template builder, not a model installer or automatic node-graph author. It does not install custom nodes, download weights, submit generation jobs, or prove model/hardware compatibility.


## Automatic workflow-to-model matching

After scanning the configured model folders and building a model-specific workflow template, choose **Find compatible models**. The matcher reads the saved inventory and the local ComfyUI `/object_info` response, then checks literal model-selector inputs in the API graph.

For each detected selector it reports:
- `compatible`: the exact filename exists in the saved inventory and is advertised by that installed ComfyUI node.
- `needs_review`: only one evidence source matched, the node does not expose a comparable choice list, or no exact match could be established.
- `missing_model`: the workflow's selected value is not among the choices advertised by that node.
- `missing_nodes`: the workflow references a node class absent from the current ComfyUI server.

The matcher intentionally uses exact names only. It does not guess that similarly named Wan/LTX/Hunyuan checkpoints are interchangeable, infer architecture from file extensions, or automatically rewrite the workflow. A `compatible` result is selector-availability evidence only; it is not proof of successful model loading, node execution, memory fit or quality. Resolve all review/missing findings and run the explicit local video smoke test before production.

API: `POST /api/comfyui/match-workflow-models` with `workflow_template_path` and optional loopback `server`.


## Hardware-aware video workflow recommendations

After running **Scan models and hardware**, build a model-specific API workflow template and select **Recommend settings for my hardware**. The advisor reads the latest saved inventory's system RAM and NVIDIA VRAM, plus the template's existing profile. It returns a conservative starting width, height, frame rate, duration and frame count, and preserves the template's aspect ratio when scaling down. The dashboard can copy the suggested values into the workflow builder fields; this is an explicit UI action, and a new template must be built to save the changed profile.

The recommendation is intentionally heuristic:
- GPU tiers use broad VRAM bands, with a conservative profile when NVIDIA VRAM is unavailable.
- Low system RAM reduces the suggested workload and can produce a high-memory-risk status.
- It does not estimate peak VRAM, benchmark hardware, infer model architecture, or know custom-node constraints.
- Model precision/quantization, attention implementation, offloading, batch size, temporal architecture and workflow-specific minimum dimensions can change requirements substantially.

The advisor never modifies an existing template or starts generation. Treat the result as a starting point, run the local video smoke test, and monitor actual RAM/VRAM. Increase resolution, FPS or duration gradually only after successful tests.

API: `POST /api/comfyui/recommend-workflow-settings` with `workflow_template_path`. The response includes hardware evidence, current and recommended profiles, notes, limitations, and explicit `runtime_verified: false` / `workflow_modified: false` markers.


## Integrated pre-generation readiness assessment

Use **Run pre-generation readiness check** after selecting a model-specific video workflow template. The assessment combines four evidence sources without submitting a generation job:

1. Workflow validation against the local ComfyUI node metadata, required inputs and explicit bindings.
2. Exact workflow model-selector matching against the saved model inventory and installed node choices.
3. Hardware-aware starting settings from the latest resource scan.
4. The latest video inference smoke-test report for the exact workflow-template revision.

The assessment reports:
- `blocked` when workflow validation fails, required model/node evidence is missing, the hardware advisor detects high memory risk, or the latest matching smoke test failed.
- `review_required` when evidence is incomplete, a selector needs review, or GPU capability is unknown.
- `ready_for_smoke_test` when workflow validation, exact selector matching and measured-GPU heuristic checks pass, but no successful smoke test exists for this exact template revision.
- `smoke_test_passed` only when those checks pass and a successful video smoke test is recorded for the exact current template SHA-256.

Video smoke-test reports now record the workflow template SHA-256 and completion timestamp. Reports from older runs without that identity, or runs against an earlier edited template, are not counted as current evidence. This avoids accidentally treating a prior successful run as proof for a changed workflow.

The assessment is read-only: it does not edit workflow JSON, start generation, install dependencies, download models or approve production use. A passing result confirms only that a short local inference completed and returned a video stream; manually inspect the clip and monitor sustained hardware use before production.

API: `POST /api/comfyui/pre-generation-readiness` with `workflow_template_path` and optional loopback `server`.


## Unified human-approved generation launcher

The dashboard now includes a **Unified generation launcher** for local ComfyUI image and video jobs.

### Job lifecycle

1. **Prepare job** validates the engine, exact model inventory entry, prompt, dimensions and local ComfyUI target. Image jobs additionally verify that the selected checkpoint is advertised by the connected ComfyUI checkpoint loader. Video jobs require the current workflow to have passed the pre-generation readiness gate, and require the selected model to match a workflow selector and the successful smoke test's exact model path.
2. **Approve job** records a named reviewer and a unique one-use approval ID. The approval is cryptographically bound to the immutable job request.
3. **Execute approved job** consumes the approval before starting a background worker. A failed attempt cannot be replayed with that approval; prepare and approve a new job after correcting the issue.
4. **Refresh job status** reads persistent job records, including ComfyUI prompt ID, queued/processing stage, completion, failure details and local output path.

Jobs are stored in `build/generation-jobs/`; approval records are stored in `approvals/generation/`. Image outputs are downloaded to `build/generated_images/`; video outputs are localized to `build/generated_video/`. Status can be queried through `GET /api/generation/jobs` or `GET /api/generation/jobs?job_id=...`.

API actions:
- `POST /api/generation/prepare`
- `POST /api/generation/approve`
- `POST /api/generation/execute`
- `GET /api/generation/jobs`

The worker uses local ComfyUI adapters only. It does not download models, install custom nodes, bypass the workflow template, or publish results. Video readiness requires a successful smoke test tied to the exact workflow SHA-256 and exact selected model path. A successful generation is not creative approval; review outputs before editing or delivery.

Progress reports show queued and processing states from ComfyUI history, not a fabricated percentage. If the Studio server restarts while a worker is active, the job is marked `interrupted` rather than automatically replayed. The consumed approval remains unusable. The local ComfyUI server must remain available throughout inference.
