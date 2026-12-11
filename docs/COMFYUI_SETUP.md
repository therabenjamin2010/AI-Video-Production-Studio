# ComfyUI image-generation backend

The Studio's ComfyUI adapter submits a standard text-to-image graph through the ComfyUI HTTP API, polls prompt history, downloads completed images into the Studio output directory, and records the local output path.

## Runtime topology and requirements

For the supported secure setup, run the Studio dashboard, ComfyUI, FFmpeg/FFprobe and model files on the **same GPU machine**.

- ComfyUI API: bind to loopback, normally `http://127.0.0.1:8188`.
- Studio dashboard: normally `http://127.0.0.1:8765`.
- Install a compatible checkpoint in ComfyUI's `models/checkpoints` directory.
- Use the exact checkpoint filename, including its extension.
- Keep ComfyUI's port private; do not expose port 8188 to the public internet.

The ComfyUI smoke-test and workflow-validation tools intentionally accept only localhost/loopback endpoints. Do not enter a public ComfyUI URL. For Android control of a GPU host, use the private authenticated access topology in [Remote GPU deployment](REMOTE_GPU_DEPLOYMENT.md).

GitHub Actions and GitHub Codespaces do not provide the supported GPU inference runtime. The Kaggle image pilot is a one-shot notebook test/export bridge, not a persistent ComfyUI server. The adapter does not provision GPUs, install custom nodes or download model weights automatically.

## Run a small image test

Start ComfyUI and confirm that `http://127.0.0.1:8188` responds on the GPU machine. Start the Studio from the repository root:

```bash
python -m studio_ui.server --host 127.0.0.1 --port 8765
```

Use **Local model and hardware resource manager** to scan the model folders, inspect the ComfyUI connection, and run the bounded image smoke test. The smoke test uses an inventoried checkpoint that ComfyUI advertises and saves its result under `build/smoke-tests/`.

For the command-line storyboard route, first create a visual-reference plan:

```bash
python -m storyboard.pipeline examples/sample-screenplay.fountain --project-id sample-short-film --output-dir build/storyboard
```

Then submit it to local ComfyUI:

```bash
python -m generation.runner build/storyboard/visual_references.json --backend comfyui --server http://127.0.0.1:8188 --checkpoint YOUR_MODEL.safetensors --output build/comfyui_manifest.json
```

Optional settings include `--width`, `--height`, `--steps`, `--cfg`, `--timeout`, and `--poll-interval`. Image outputs can be localized to the Studio output directory with `--image-output-dir`.

## Video workflows

Video generation requires a separate ComfyUI API-format workflow, compatible video model, custom nodes and exact model-specific bindings. Use the resource manager to validate the workflow and model selector, then run the bounded video smoke test before preparing production jobs. A successful image test does not establish video readiness.

## Output and limitations

The generation manifest records job IDs, backend, status, model filename and source ComfyUI image URL. Completed images are downloaded to the configured local output directory so the Studio can preview them without depending on the ComfyUI URL.

The base command-line adapter uses a basic checkpoint + CLIP + KSampler + VAE + SaveImage graph. Advanced reference conditioning, ControlNet, LoRA selection and model-specific video graphs depend on their configured workflow templates and installed custom nodes. A technically successful smoke test does not prove visual quality, identity consistency, model suitability, production speed or sufficient resource headroom. Review outputs before scaling up.
