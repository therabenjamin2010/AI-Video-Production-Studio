# Five-task implementation update — 2026-12-14

This note records what was implemented and what remains blocked. A passing CI run is not a substitute for model inference evidence.

## 1. Wan quality and genuinely separate shots

- The real-media integration report was inspected. Its Wan source is a real 1.0625-second, 480×320 H.264 clip from Wan 2.1 T2V 1.3B FP16 on two Tesla T4 GPUs.
- The previous integration export loops that one short source to cover narration. It is correctly classified as a one-shot integration smoke, not a multi-shot film.
- The production path already prepares one video-generation job per storyboard shot in `production/shot_video_launcher.py`; it requires a transferred reference image for every shot and keeps each job awaiting individual approval.
- `scripts/assemble_independent_wan_shots.py` rejects duplicate source hashes, refuses one-shot assembly, and never loops or stretches short source clips. The CPU workflow validates assembly logic with two distinct synthetic test clips only.
- **Not yet achieved:** two or more visually distinct Wan-generated shots assembled into a coherent film, and improved aesthetic quality/resolution/duration. The separate shot-002 output is still not retrievable from Kaggle's output API. No extra GPU job was launched.

## 2. Character and environment continuity

- The scene-to-shot planner preserves character IDs, approved voice assignments, scene order, shot metadata, aspect ratio and style.
- The video request builder carries reference asset IDs, a per-shot reference image filename and the consistency profile ID into each shot request.
- The continuity engine audits approved character/environment baselines, stable voice IDs, locked visual attributes and shot state.
- Visual-reference and keyframe approval stages remain human-gated before video generation.
- **Limit:** the current continuity engine validates structured metadata and reference reuse; it does not prove pixel-level face/wardrobe identity across independently generated footage. Automated visual identity scoring remains a follow-up.

## 3. Sound effects, ambience and music

- The scene-to-shot package emits scene-level music and shot-level sound cues.
- The audio package supports licensed local asset matching, generated unmatched effects/ambience, separate music generation, dialogue synchronization, mixing and final audio rendering.
- The browser UI already exposes audio readiness, sound-plan preparation, dialogue synthesis, SFX/ambience backend selection, music backend selection, and audio-aware assembly.
- The real-media integration smoke has been extended to create a project-original procedural door-creak/latch SFX and mix it with its existing procedural ambience, score and real Piper dialogue. This is deterministic project-generated audio, not MOSS or ACE-Step model inference.
- **Not yet achieved:** verified MOSS-generated effects or ACE-Step-generated score in the final film. Those model paths require their own runtime and licensing checks.

## 4. MOSS inference safety and recovery

- The MOSS adapter now has a hard pre-load gate: CUDA must be available, FP16 must be selected, and the working filesystem must have at least 12.5 GiB free before `from_pretrained` can run.
- CPU mode and BF16 are rejected by the adapter's Studio gate. The threshold matches the existing MOSS disk preflight; the 14 GiB target remains recommended.
- The gate is tested with mocked runtime conditions and does not download model weights.
- The latest recovered Kaggle MOSS audio status was `QUEUED`; no output report or generated MOSS audio has been verified. The earlier measured 12.16 GiB disk headroom remains below the 12.5 GiB hard gate. Do not remove the virtual environment/source or lower the threshold.

## 5. User-facing production interface

- The browser UI already exposes project creation, style and aspect-ratio selection, scene-to-shot planning, per-shot job preparation, asset workspace, voice casting, audio readiness and generation, audio-aware assembly, review, approval and rendering.
- Server routes connect the planner, per-shot job preparation, audio package and assembly services. The server does not accept arbitrary shell commands; production stages are run through the validated orchestrator.
- The updated integration smoke validates the generated MP4 exports at landscape 16:9, portrait 9:16 and square 1:1.
- **Limit:** the interface is a browser-based local control panel, not yet a hosted multi-user SaaS product. A mobile-friendly remote deployment, account system, secure job queue and commercial licensing review remain separate work.

## Validation rule

A task is called complete only when its corresponding real output is recovered and inspected. CI success proves code paths and mocked/synthetic checks; it does not prove Wan multi-shot generation, visual identity, MOSS inference, or ACE-Step music inference.
