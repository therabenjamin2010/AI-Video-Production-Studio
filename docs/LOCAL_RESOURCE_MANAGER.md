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
