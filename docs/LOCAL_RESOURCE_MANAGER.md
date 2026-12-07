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
