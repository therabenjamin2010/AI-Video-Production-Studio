# Visual Asset Quality Control

The first Visual QC milestone inspects real local still-image outputs from a generation manifest.

## Run

After image generation has completed and its output files are accessible locally:

```bash
python -m quality.visual_qc build/keyframe_manifest.json \
  --base-dir . \
  --output build/visual_qc_report.json
```

Install Pillow for image decoding and quality measurements:

```bash
python -m pip install Pillow
```

The standard-library fallback still checks file existence, size and SHA-256 hashes, but reports that Pillow-dependent checks were unavailable.

## Checks

- Local file existence, non-empty bytes, supported still-image extension and decodability.
- Image width, height and aspect ratio.
- Very low pixel variance (possible blank/nearly uniform output).
- Exact byte-identical duplicate files.
- Generation failures, simulated outputs and remote URLs that have not been downloaded.

Errors block human-review readiness; warnings request review. This is a triage report, not an automatic aesthetic score.

## Deliberate limits

This release does **not** identify faces, verify that a character is the same person, detect wardrobe/prop/environment changes, judge shot composition, or compare style semantics. Those need approved reference images and a configured local vision/embedding model. The report explicitly sets `semantic_visual_analysis_performed=false`; no such model is bundled or silently called. The next increment can add an opt-in OpenCLIP embedding adapter and reference-to-shot similarity reports, subject to model and dependency licensing.
