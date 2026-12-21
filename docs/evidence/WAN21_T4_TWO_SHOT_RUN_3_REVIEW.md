# Wan 2.1 T4 two-shot generation — Run #3

- GitHub Actions run: https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/50758270451
- Workflow result: success
- Kaggle generation: completed; two independently generated shots
- GPU: 2 × Tesla T4
- Model: Wan 2.1 T2V 1.3B FP16
- Generation settings: 832×480, 17 frames per shot, 20 steps, CFG 6, 16 FPS
- Two-shot master: H.264 MP4, 832×480, 34 decoded frames, 2.125 seconds
- Evidence artifact: wan21-two-shot-film-candidate (GitHub artifact ID 17420374598; expires 2027-01-04)

## Technical result

Both source clips passed generation and decode validation. The workflow assembled them into a master without looping either source. Source hashes were distinct. Model download, live ComfyUI node-schema validation, CUDA availability and inference were confirmed by the run report.

## Visual review notes

The contact sheets were inspected after downloading the evidence bundle.

- Shot 1 depicts a small dark wooden boat viewed nearly head-on in a narrow, lush mangrove channel.
- Shot 2 depicts a different-looking wooden boat in side profile on a wider, open river at sunset.
- The subject category is similar, but the boat design, camera angle, lighting and environment differ substantially. Same-object identity and scene continuity are therefore **not established**.
- The sampled frames show only subtle visual change; the contact sheets alone do not establish convincing motion quality.

## Release decision

**Technical generation: PASS. Visual continuity: REVIEW REQUIRED. Release: NOT APPROVED.**

This is a short two-shot model smoke test, not a finished film. Before accepting it, a human reviewer must watch both clips and the assembled master at full playback speed. A future continuity-conditioned or reference-conditioned workflow is needed to preserve the same boat and environment across shots.
