# Wan 2.1 T4 two-shot film candidate

## Purpose

This bounded experiment is the next step beyond the earlier one-shot integration smoke. It generates two separate Wan 2.1 T2V 1.3B FP16 clips in one Kaggle session, then assembles the actual clips without looping either source.

## Shot plan

1. **Shot 001 — wide follow:** one small weathered wooden fishing boat with a dark blue hull and tan canvas canopy, followed from behind along a tropical mangrove river at dawn.
2. **Shot 002 — side track:** the same described boat and river, photographed from a parallel water-level camera.

The notebook uses separate seeds (424242 and 424243), distinct prompts and unique ComfyUI output prefixes. Both clips use 832×480, 17 frames, 20 sampling steps and 16 fps. The model and ComfyUI are loaded once per notebook session, then reused for both shots.

## Technical acceptance

The notebook refuses to mark the run successful unless:

- Both ComfyUI prompts complete successfully.
- Both clips are recovered and decode to at least 16 frames at 832×480 or higher.
- The two source MP4 SHA-256 hashes are different.
- FFmpeg assembles the two sources into a master with at least 32 decoded frames.
- The master is not created by looping either source.
- A JSON report, two source clips, master MP4, two contact sheets, logs and checksums are packaged.

A technical pass is not visual acceptance. Contact sheets require human review.

## Quality-direction update (2026-12-16)

The candidate notebook now uses more explicit live-action documentary shot direction (subject geometry, camera placement and movement, lighting, environment and physical behaviour) and exports eight evenly spaced frames per shot for human temporal review instead of four. This improves prompt control and review coverage, but it does not guarantee visual quality or identity continuity. Apply the [Production-quality acceptance standard](PRODUCTION_QUALITY_ACCEPTANCE_STANDARD.md) and reject weak footage rather than assembling it.

## Continuity limitation

These are independent text-to-video generations. Repeating the boat description and using related shot composition does not guarantee identical boat identity, hull geometry, canopy or environment. The experiment can reveal whether the model preserves enough continuity to be useful; it cannot promise that outcome. If continuity fails, the next step is reference-image-conditioned generation (I2V) using one approved keyframe, not simply more prompt wording.

## How it is launched

GitHub Actions workflow: `.github/workflows/kaggle-wan21-t4-two-shot-film.yml`.

It is manual-dispatch only. Before pushing a new GPU kernel it checks that the previous `ai-video-studio-wan21-t4-shot-002` Kaggle kernel is terminal (COMPLETE, ERROR or CANCELLED). If the old kernel is still QUEUED/RUNNING/INITIALIZED, the workflow refuses to submit a second GPU job. Kaggle credentials must already exist as repository Actions secrets.

After the prior kernel is terminal, run **Actions → Kaggle Wan 2.1 T4 two-shot film candidate → Run workflow**. The workflow submits the private notebook, polls for up to 90 minutes and uploads the recovered report and media bundle as a GitHub Actions artifact.

## Current state

- Notebook and guarded workflow committed.
- Static notebook test added.
- CI confirms notebook syntax, separate prompts/seeds, distinct-source hash check and no-loop FFmpeg assembly.
- **No two-shot GPU inference has yet been run.** The earlier shot-002 kernel was last verified QUEUED by the 2026-12-14 14:08 UTC monitor. The new workflow must not be launched until that older kernel is terminal.
- No claim of successful visual continuity or production quality is made.

## Data-safety guard

The notebook uses a dedicated `ComfyUI_wan21_two_shot_candidate` directory. If that directory already exists, it stops rather than overwriting or deleting it. Cleanup removes that directory only if the current notebook run created it. It does not target a generic pre-existing `ComfyUI` folder.

## Predecessor run result (2026-12-14)

The old shot-002 kernel is currently at version v2 and still reports QUEUED. Its historical v1 output has now been recovered successfully through the version-aware recovery path. Version v1 completed a one-shot smoke at 480×320, 17 frames, 8 steps; its MP4 is technically decodable but visibly distorted and not production-acceptable. The two-shot candidate remains unsubmitted until v2 is terminal. See the runtime validation status document for the recovered artifact and test run.
