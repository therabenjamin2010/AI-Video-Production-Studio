# Video technical QC and reference-conditioned model decision

## Technical QC utility

Run after rendering a candidate clip:

```bash
python scripts/video_quality_report.py path/to/candidate.mp4 --output build/qc/candidate-report.json
```

The utility uses FFprobe to record duration, dimensions, frame rate, frame count, codecs and audio-stream count. FFmpeg black-frame and freeze detectors flag possible technical defects. A warning is a prompt for review, not an automatic rejection: intentional fades or still shots can trigger detectors.

The report deliberately does not calculate an overall quality score. It cannot determine whether a person, vehicle or prop is correctly formed; whether identity is consistent; whether motion looks natural; or whether a cut works editorially. Those remain mandatory human checks under [the production-quality acceptance standard](PRODUCTION_QUALITY_ACCEPTANCE_STANDARD.md).

Requirements: FFmpeg and FFprobe installed and available on PATH. The utility does not modify the source video.

## Reference-conditioned model decision (16 December 2026)

| Candidate | Reference conditioning | Free T4 suitability | Decision |
|---|---|---|---|
| Existing Wan 2.1 T2V 1.3B | No; text-to-video | Already tested, but weak footage | Keep only as a baseline |
| Wan 2.1 I2V 14B | Yes | Not a practical first T4 target | Do not schedule on T4 |
| Stable Video Diffusion XT 1.1 | Yes; one conditioning image | Worth a small controlled feasibility test, subject to actual T4 memory/runtime | Candidate, not approved |
| CogVideoX I2V family | Yes for I2V checkpoint | Must verify exact checkpoint, memory profile and ComfyUI workflow | Research candidate only |

The official Wan repository distinguishes its small T2V-1.3B model from the I2V-14B model. The T2V checkpoint must not be described as image-conditioned. See https://github.com/Wan-Video/Wan2.1 and https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B.

The SVD 1.1 model card describes a still-image-conditioned model generating 25 frames at 1024×576, but also documents short output, limited text control, possible low motion and imperfect photorealism. It directs commercial users to Stability AI's licensing terms. See https://huggingface.co/stabilityai/stable-video-diffusion-img2vid-xt-1-1.

CogVideoX has smaller and larger checkpoints with different memory/quality trade-offs; the exact I2V checkpoint must be independently checked rather than substituting a T2V checkpoint. See https://huggingface.co/zai-org/CogVideoX-5b.

## Required feasibility gate before any model is selected

1. Verify the exact model repository, checkpoint variant, licence and inference workflow.
2. Verify that the workflow accepts an input image as a conditioning frame; prompt-only generation does not pass.
3. Run a preflight on the actual free GPU: available VRAM, disk, RAM, dependency versions and model download size.
4. Generate one short test from an approved reference image. Record the model revision, seed, settings, runtime, peak memory and output hash.
5. Inspect the complete clip and contact sheet. Reject identity drift, malformed subjects, frozen motion, severe flicker or implausible movement.
6. Only after the test passes should the workflow be integrated into the Studio's normal per-shot approval queue.

No new GPU inference is started by this document or by the QC utility. No paid compute is permitted without explicit user approval.
