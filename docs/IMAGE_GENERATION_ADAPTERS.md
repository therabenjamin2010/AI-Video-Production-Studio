# Image-generation adapter layer

The generation package defines a provider-neutral contract for image generation. The core pipeline passes an ImageGenerationRequest to an adapter and receives an ImageGenerationResult. Future adapters can connect to local open-source inference servers without changing screenplay parsing, character bibles, visual references, or shot planning.

## Run the no-cost mock workflow

First create the visual-reference plan:

    python -m storyboard.pipeline examples/sample-screenplay.fountain --project-id sample-short-film --output-dir build/storyboard

Then validate every planned reference request:

    python -m generation.runner build/storyboard/visual_references.json --backend mock --output build/generation_manifest.json

The mock adapter validates request fields and emits a manifest. It intentionally creates no image, downloads no model, and makes no network call. A simulated result is not a successful image-generation result.

## Adapter contract

Implement ImageGenerationAdapter.generate(request) and return an ImageGenerationResult. Preserve the request job_id in the result. Report failures explicitly; never mark an asset available unless a real output exists and has been checked. Keep model name, seed, dimensions, reference inputs, output URI, and licensing/provenance metadata with each generated asset.

## Next integration

A local ComfyUI adapter is the first planned open-source backend. It should submit a workflow to a locally running ComfyUI server, poll its prompt history, retrieve output metadata, and return a real output URI. It must detect an unavailable server and fail clearly. Model weights are not bundled in this repository; users must select models whose licenses permit their intended use. Hardware requirements depend on the selected model and resolution.
