# Wan 2.1 shot-002 visual-quality candidate v2

## Purpose

Run a fresh, isolated comparison against the recovered legacy shot-002 MP4. The legacy clip was 480x320, 17 decoded frames, and approximately 1.06 seconds; it passed container decoding but failed human visual review because the boat and mangrove river were distorted.

## Candidate settings

The v2 notebook is copied from the existing improved shot-002 configuration and preserves its intended quality changes:

- 832x480 output
- 17 frames
- 20 KSampler steps (the older smoke used 8)
- CFG 6
- uni_pc sampler with simple scheduler
- fixed seed 424242 for repeatability
- photorealistic documentary prompt and negative prompt

The candidate writes distinct v2 report, log, MP4, contact sheet and ZIP names. It uses a dedicated `ComfyUI_wan21_t4_shot_002_v2` directory, refuses to overwrite it if it already exists, and removes it only when this execution created it.

## Launch and safety

Workflow: [Wan 2.1 T4 improved visual-quality candidate](../.github/workflows/kaggle-wan21-t4-shot-002-quality-v2.yml)

The workflow is manual (`workflow_dispatch`). Before submitting anything it must prove that both the previous shot-002 kernel and the v2 candidate kernel are terminal. If either is queued, running, initialized, or has an unknown status, it stops without submitting another GPU job.

The workflow validates the report's requested settings and actual decoded resolution/frame count before uploading evidence. It does not perform semantic image understanding. A human must inspect the contact sheet and MP4 to decide whether the boat, river, vegetation, water reflections and frame-to-frame motion are coherent.

## Acceptance criteria

1. Kaggle reports the v2 kernel COMPLETE.
2. Report confirms real video inference and the exact requested 832x480 / 20-step settings.
3. Actual MP4 decodes at no less than 832x480 and at least 16 frames.
4. Human visual review confirms a recognizable single fishing boat, coherent mangrove river environment, plausible water movement, and no severe distortion/flicker.
5. Compare the v2 clip against the recovered legacy clip before adjusting prompt, seed, sampler, or model.

A technical pass alone is not a visual-quality pass. Until a new artifact is recovered and inspected, v2 remains prepared but unexecuted.
