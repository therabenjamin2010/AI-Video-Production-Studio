# Video generation quality modes

The Studio provides two request profiles:

- Balanced Quality & Speed (balanced): 832×480 at 16 fps, with workflow-specific sampling effort.
- Maximum Quality (maximum): 832×480 at 16 fps for the current Wan 2.1 1.3B T2V workflow, with more sampling effort (12 vs. 6 steps). The model-specific profile is provisional and has not been benchmarked.

These combine request settings with a workflow-declared model profile. A ComfyUI workflow must bind width, height, and fps or frames for the settings to affect inference. Sampling steps are model/workflow-specific. The Wan 2.1 1.3B workflow declares its own `quality_profiles` and binds KSampler steps explicitly. Other workflows must declare their own supported profiles; the adapter does not assume that step counts transfer between models.

The selector does not install/download a model, automatically select a model, start generation, or bypass exact-workflow readiness checks. Use Maximum only when the selected model, workflow and hardware pass readiness. Explicit per-job width, height and FPS overrides take precedence. Balanced is the default.

The current Wan 2.1 1.3B maximum mode is not a claim of hyper-realism or maximum possible model quality. It only increases sampling effort.

### Observed Wan 2.1 T4 smoke evidence (29 December 2026)

A live ComfyUI generation completed on a Kaggle session with 2 × Tesla T4 GPUs, using the Wan 2.1 T2V 1.3B FP16 checkpoint, FP8-scaled UMT5 encoder and Wan VAE. The run completed in 351.89 seconds and produced a valid H.264 MP4: 480×320, 16 FPS, 17 frames, 1.0625 seconds. The ComfyUI API graph was validated against the live node schema and the protected Python/CUDA package stack remained unchanged.

A visual review of sampled frames found a stylized illustration rather than photorealistic output, with visible frame-to-frame foreground changes/artifacts. This is a successful **execution smoke test only**, not a quality benchmark, production acceptance, or proof of character continuity. The clip used the 1.3B text-to-video model and is not image-conditioned.

Evidence is retained in GitHub Actions run [52474220238](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/52474220238), artifact `kaggle-wan21-t4-verified-video-smoke`. MP4 SHA-256: `07acc201e6afe2b5736edc6679cac1da8b4132dd6d10629e62bd23e3fc9d3a39`.

Do not use this result to enable Maximum Quality as production-ready. The next visual feasibility gate remains the separately running reference-conditioned SVD XT pilot; no output is accepted until its artifact is recovered and reviewed.

## Wan 2.2 TI2V-5B ComfyUI pathway

The Studio now includes `workflows/wan2.2_ti2v_5b_t2v_api.json`, an API-format text-to-video graph based on the official Comfy-Org Wan 2.2 TI2V-5B native workflow. Select **Wan 2.2 TI2V 5B** in the unified generation launcher to select this graph. The 2.2 model supports both T2V and I2V, but this first graph deliberately enables T2V only; I2V needs a separate reference-image input graph and upload binding.

Required ComfyUI model files (download separately; Studio does not download them):
- `diffusion_models/wan2.2_ti2v_5B_fp16.safetensors` (~9.31 GB)
- `vae/wan2.2_vae.safetensors` (~1.31 GB)
- `text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors` (~6.27 GB)

The official ComfyUI guide says the 5B workflow should fit on 8 GB VRAM with native offloading. This is guidance, not a guarantee for every runtime. The maximum profile requests 1280×704 at 24 FPS and 20 sampling steps; the balanced profile requests 832×480 at 16 FPS and 12 steps. Both are capped at 33 frames (approximately 1.3 seconds at 24 FPS or 2 seconds at 16 FPS). Run local ComfyUI workflow validation, exact model matching, hardware advice and the pre-generation readiness gate before starting a job. The Studio does not claim runtime success or visual quality until an actual clip is generated and reviewed.


## Wan 2.2 image-to-video

The Studio includes `workflows/wan2.2_ti2v_5b_i2v_api.json`. In the unified generation launcher, choose **Wan 2.2 TI2V 5B · Image-to-video** and upload a reference image in the launcher (PNG, JPG/JPEG or WebP; maximum 25 MiB). The Studio validates the image signature and saves it inside the project workspace before job preparation. The upload endpoint rejects invalid base64, mismatched file signatures, unsupported extensions and oversized files. Job preparation rejects missing files and paths that escape the project.

After the approved job starts, the ComfyUI adapter uploads the reference image to the configured ComfyUI server's `/upload/image` endpoint, then binds the returned input filename to the graph's `LoadImage` node. The graph connects that image to `Wan22ImageToVideoLatent.start_image`. The CLI runner also accepts `--reference-image /path/to/image.png`; in that path the adapter uploads the file directly.

A pre-uploaded ComfyUI input filename can alternatively be supplied to the generation API. This first implementation uses one start image, not multi-reference character conditioning, first/last-frame control or a guarantee of identity preservation. The actual degree of subject consistency must be assessed from generated clips.

The same Wan 2.2 model files are required as the TI2V-5B text-to-video workflow. Local workflow validation, exact model matching and a successful smoke test for the selected I2V workflow revision are still mandatory before job approval and execution. No model weights are bundled or downloaded by the Studio.


## Cross-shot character and environment references

The production workflow now passes both `shot_reference_map.json` and `character_reference_map.json` to the per-shot video runner. Each shot resolves one start image using this order:

1. An explicit `generation.reference_image_filename` assigned to that shot.
2. The generated shot keyframe from `shot_reference_map.json` (preferred for I2V because it captures the intended multi-subject composition).
3. The first available character master reference listed in the shot's `continuity.character_ids`.
4. The environment master reference listed by `continuity.location_id`.
5. An optional shared reference image supplied to the runner.

Every video request records `reference_image_source` in its manifest so the chosen source can be audited. If no image resolves for an I2V job, the adapter rejects the request rather than silently generating text-to-video.

This is reference routing, not a guarantee of identical faces or wardrobe. Wan TI2V-5B's current Studio graph accepts one start image per shot. For shots containing several characters, the shot keyframe is therefore preferred; it should be generated and reviewed with the character/environment references before animation. The current still-image keyframe adapter conditions on only one master reference image at a time, so multi-character identity conditioning during keyframe creation remains a limitation. The structured continuity report is metadata-only and does not perform face recognition. Visual consistency must be evaluated on generated stills and clips.


### Approved visual-bible prompt locks

The production workflow also supplies `storyboard/characters.json` and `storyboard/environments.json` to the video runner. For each shot, the runner adds concise visual constraints from the matching bible records only when their status is `approved`. Character constraints may include approved face, hair, build, age appearance, baseline wardrobe, palette and locked traits. Environment constraints may include approved architecture, layout, materials, lighting, weather, palette and locked traits. Unapproved or incomplete records are not promoted into prompt facts.

These prompt locks supplement the shot keyframe and reference image; they do not replace them or guarantee visual identity. The shot request manifest retains the resulting prompt and records which reference-image source was selected. The tests for this behavior have been added but have not yet been executed in a repository runtime.

### Approved continuity locks during keyframe generation

The integrated workflow now passes `storyboard/characters.json` and
`storyboard/environments.json` into the shot-keyframe stage and declares both
files as storyboard outputs. For each shot, the keyframe prompt includes
visual-identity and environment details only from bible records whose
`status` is `approved`. For multi-character shots, approved locks for every
listed character are included in text even though the current image adapter
still selects only one conditioning reference image (the first available
character master, then the environment master). This improves prompt-level
consistency but does not provide simultaneous multi-image identity conditioning
or guarantee identical faces and wardrobe. The added unit tests are authored
but have not been executed in this environment.

### Per-shot reference coverage audit

The keyframe manifest now includes `reference_audit` and
`reference_audit_summary`. Each shot records all available character-master
references, missing character IDs, the environment fallback, the selected
reference and its source, and whether multiple available character references
are being reduced to one conditioning image. The audit distinguishes missing
character references from the multi-character/single-reference limitation.
This is a structural coverage check, not visual face-recognition or identity
verification. It does not claim that the generated image matches the reference.
The image backend remains standard single-image ComfyUI img2img; true
multi-image conditioning requires a separately validated workflow and its
required custom nodes. Tests are authored but have not been executed.

 
### Strict keyframe continuity preflight

The shot-keyframe CLI supports optional `--strict-continuity`. When enabled, it evaluates the structural reference audit before submitting any image-generation request and stops if a shot has missing character references, requires multiple simultaneous reference images (unsupported by the current single-image backend), or has no conditioning image. Without the flag, generation remains permissive and the audit is still written to the manifest. This is a prevention gate, not visual identity verification. Tests have been authored but not executed.


### Runtime discovery of multi-reference capabilities

The ComfyUI inspection report and pre-generation readiness report now probe `/object_info` for `IPAdapterUnifiedLoader`, `IPAdapterAdvanced` and `Wan22ImageToVideoLatent`. It reports whether the IPAdapter nodes are present, but deliberately labels that result as **node presence only**: compatible checkpoint family, IPAdapter weights and CLIP Vision encoder must still be verified. The IPAdapter documentation describes image conditioning and model-loader requirements; it does not establish compatibility with Wan 2.2.

For Wan 2.2 I2V, the inspected Studio graph uses `Wan22ImageToVideoLatent.start_image`, a single start-frame input. The Studio therefore reports this path as single-reference-only and does not route multiple character masters into it or imply that IPAdapter can patch a Wan model. The next supported route is to validate a separate multi-reference still-image workflow on a compatible image checkpoint, use its reviewed composite shot keyframe as the single Wan start frame, and keep the limitation explicit until an end-to-end clip is visually reviewed.

Capability inspection is read-only and appears as a dedicated readiness stage: it does not install custom nodes, download adapter weights, or submit a generation job. Tests for the report logic have been authored but not executed.

References:
- ComfyUI IPAdapter Plus node overview: https://github.com/Comfy-Org/workflow_templates/blob/main/site/knowledge/custom-nodes/comfyui-ipadapter-plus.md
- ComfyUI IPAdapter Plus implementation and compatibility notes: https://github.com/cubiq/ComfyUI_IPAdapter_plus
- ComfyUI built-in Set Reference Latent documentation (multiple references only when the model supports it): https://docs.comfy.org/built-in-nodes/ReferenceLatent


### IPAdapter model inventory and node-schema preflight

The read-only ComfyUI inspection now captures the actual input schema and enumerated choices returned for IPAdapterUnifiedLoader and IPAdapterAdvanced, and queries the standard model-list endpoints for checkpoints, IPAdapter weights, CLIP Vision encoders, LoRAs and VAEs. The readiness report distinguishes missing custom nodes, unavailable model-folder listings, missing candidate files and candidate files whose compatibility remains unverified. This is inventory evidence only: filenames do not prove architecture or weight pairing, and the Studio still does not construct or enable an IPAdapter workflow automatically. No files are downloaded or installed. A real compatible checkpoint/adapter/CLIP Vision combination and generated still-image test are required before multi-reference keyframe generation can be enabled.

### Opt-in multi-reference still-image workflow gate

Added production/ipadapter_workflow_gate.py as a conservative eligibility gate for a proposed IPAdapter API graph. It requires both installed node classes, the exact selected checkpoint/IPAdapter/CLIP Vision files to appear in the current ComfyUI inventory, and an explicit operator review of checkpoint-adapter pairing, CLIP Vision pairing and multi-image batch semantics. An eligible result means only that a bounded manual still-image smoke test may be considered; it does not submit a workflow, generate an image, or approve visual quality. This is deliberately separate from Wan 2.2 I2V, which remains single-start-image only. Tests are authored but have not been executed against a live ComfyUI server.

### Strict IPAdapter multi-reference candidate preflight

The pre-generation readiness report now includes a separate `ipadapter_multireference` stage. It stays `not_configured` unless both of these project-local files exist:

- `workflows/ipadapter_multireference_still_api.json`: an API-format ComfyUI graph.
- `build/ipadapter_compatibility_review.json`: an operator-reviewed JSON record.

When configured, the gate checks that the graph contains exactly one `IPAdapterUnifiedLoader` and one `IPAdapterAdvanced`; the loader's model input comes from `CheckpointLoaderSimple`; the checkpoint filename matches the reviewed filename; the loader preset is offered by the installed schema and matches the review; the adapter and model outputs are distinct and connected to the correct apply-node inputs; and the reference image is connected from a node whose live schema declares an `IMAGE` output. It also checks the exact checkpoint, IPAdapter and CLIP Vision filenames against the live ComfyUI inventory.

The review record must include `checkpoint_file`, `ipadapter_file`, `clip_vision_file`, `loader_preset`, and explicit true values for `checkpoint_adapter_pairing_verified`, `clip_vision_pairing_verified`, `multi_image_batch_semantics_verified` and `reviewed_by_operator`. The operator is responsible for confirming the evidence; the gate does not infer compatibility from names or file presence.

A passing result is only `eligible_for_manual_smoke_test`. It does not generate an image, submit a workflow, enable the feature in the UI, or prove that a multi-image batch is combined correctly. The next step must be a manually supervised, low-resolution still-image test on the exact connected ComfyUI runtime, followed by visual inspection. No candidate workflow is bundled because no live ComfyUI schema/model inventory has yet been supplied for this project. The readiness stage is read-only and does not install nodes or download weights.


The multi-reference candidate gate additionally requires an explicit `ImageBatch` path that combines at least two distinct `LoadImage` nodes before the `IPAdapterAdvanced.image` input. It verifies the live `ImageBatch` schema exposes `image1` and `image2`, checks their IMAGE links, and requires the adapted MODEL output to feed a downstream node's `model` input. A graph that uses only one image, leaves the adapted model output orphaned, or omits the batching node is blocked even if its operator review claims multi-image support. This is structural validation only: it still cannot prove the custom node actually combines embeddings as intended, so a manual runtime smoke test and visual review remain mandatory.


The multi-reference graph check also rejects duplicate filenames: two LoadImage nodes pointing to the same file do not count as two distinct references. The candidate must identify at least two different, non-empty reference image filenames.


### Read-only ComfyUI runtime discovery command

To collect actual runtime evidence without generating media or downloading model weights, start the ComfyUI instance you already have available, then run this command from the Studio repository root:

```bash
python -m production.inspect_comfyui_runtime
```

The command writes `build/runtime-inspection/comfyui-runtime-report.json`. It records the live ComfyUI version/device response, installed node input schemas and model-folder listings, including the IPAdapter and Wan I2V capability evidence. It is read-only with respect to ComfyUI: it does not install nodes, download weights, upload images, submit workflows or start generation. The default endpoint is `http://127.0.0.1:8188`; a different loopback port can be supplied with `--server`. The report destination can be changed with `--output`, but must remain inside the project. If ComfyUI is not running or the API is unreachable, the command writes a failure report with the reason instead of pretending the runtime was inspected.

This is the next low-cost checkpoint before designing a model-specific multi-reference graph. The resulting report must be reviewed before any workflow is authored; do not install custom nodes or download adapter/model weights merely to make the inspection pass.


The Studio dashboard also provides **Inspect and save report** beside the local ComfyUI inspection controls. It runs the same read-only inspection and persists either the verified report or a failure report to `build/runtime-inspection/comfyui-runtime-report.json`. The complete JSON is displayed in the dashboard and includes an inspection timestamp plus explicit false flags for generation, workflow submission, model downloads and node installation. This browser workflow does not require terminal access.
The pre-generation readiness check consumes this saved report only when it is successful, matches the currently configured ComfyUI endpoint, contains the required reference-conditioning inventory, and is no older than 30 minutes. The IPAdapter inventory must be a structured object; a missing or null inventory is classified as incomplete rather than treated as fresh evidence. Future-dated timestamps beyond the 60-second clock-skew allowance are rejected. Automated tests cover malformed, failed, stale, future-dated, timezone-naive, endpoint-mismatched and incomplete reports, and verify that a stale report prevents live node-schema probes. Missing, stale, malformed or mismatched reports are reported as unavailable; the dashboard asks you to inspect and save again. The IPAdapter workflow gate still reads live node schemas and requires explicit operator compatibility review, so a saved inventory alone cannot approve a workflow.
