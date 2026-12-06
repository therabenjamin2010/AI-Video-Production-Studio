# One-click local diagnostics

The Visual Production Workspace includes **Run available local QC + build briefs**.
The action runs only checks supported by files and dependencies already present
inside the project directory, then builds evidence-linked shot correction briefs
when a visual or video review package exists.

## Checks

- **Technical still-image QC:** reads `keyframe_manifest.json` (or
  `shot_reference_map.json`) and checks local image integrity, dimensions,
  near-blank images and byte-identical duplicates.
- **Technical video QC:** reads `video_manifest_local.json` and uses local
  `ffprobe` when installed to inspect streams, codec, duration and resolution.
  Missing ffprobe is reported per clip; it is not installed automatically.
- **Temporal motion QC:** reads an existing `video_analysis_manifest.json`.
  It runs OpenCV frame-difference and optical-flow heuristics only when OpenCV
  is already installed. Missing manifest or OpenCV is an explicit skip.

Reports are written under `build/`:
`shot_visual_qc_report.json`, `video_qc_report.json`, and
`temporal_consistency_report.json` when applicable. The correction plan is
written to `build/shot_correction_plan.json`.

## Safety and limitations

This action does not download model weights, generate images or video, rewrite
prompts, approve a correction, or execute regeneration. Mock/simulated outputs
are explicitly marked not inspected. The basic still/video checks are technical
only. OpenCV temporal measurements are heuristics and can flag intentional cuts
or still shots; a human must review the evidence. Face, wardrobe, prop, semantic
and identity checks are not auto-run by this action because they require
explicitly configured local models/providers and approved references.

A skipped diagnostic is not a pass. The action returns each check's status,
output path, summary and skip reason so the operator can see exactly what ran.
