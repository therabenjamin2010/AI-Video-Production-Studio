# ComfyUI image-generation backend

The ComfyUI adapter submits a standard text-to-image graph through the ComfyUI HTTP API, polls the prompt history endpoint, and records the returned image URL. It uses Python's standard library; no additional Python package is required.

## Requirements before running

1. Run ComfyUI on a machine or hosted instance you control.
2. Make its HTTP server reachable from the machine running this studio.
3. Install a compatible checkpoint in ComfyUI's models/checkpoints directory.
4. Confirm the checkpoint filename exactly, including its extension.

The repository and GitHub Actions do not host or execute ComfyUI. The adapter does not download model weights. Model licensing, available VRAM/RAM, and inference speed depend on the checkpoint and hardware you choose.

## Run it

Generate the visual-reference plan first:

    python -m storyboard.pipeline examples/sample-screenplay.fountain --project-id sample-short-film --output-dir build/storyboard

Then submit the references to a local ComfyUI server:

    python -m generation.runner build/storyboard/visual_references.json --backend comfyui --server http://127.0.0.1:8188 --checkpoint YOUR_MODEL.safetensors --output build/comfyui_manifest.json

Optional settings include --width, --height, --steps, --cfg, --timeout, and --poll-interval. The default server is http://127.0.0.1:8188. Use a reachable server address if ComfyUI is running on another machine.

## Output and limitations

The manifest records job IDs, backend, status, model filename, and the ComfyUI /view URL for each completed image. That URL is normally reachable only by clients that can access the same ComfyUI server. The adapter currently uses a basic checkpoint + CLIP + KSampler + VAE + SaveImage workflow. It does not yet support image-to-image reference conditioning, ControlNet, LoRA selection, automatic model discovery, output downloading, or visual quality/identity scoring. Those are subsequent adapter improvements.
