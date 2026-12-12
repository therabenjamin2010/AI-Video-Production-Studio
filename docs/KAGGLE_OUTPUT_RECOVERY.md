# Kaggle output recovery guide

The Studio has already submitted the Wan video, Piper voice and MOSS audio notebooks, plus the image-generation and ComfyUI CPU smoke notebooks, to Kaggle. Their kernels reported completion, but earlier attempts to retrieve the output files were rate-limited by Kaggle. The recovery workflow retrieves existing kernel output; it does **not** launch another GPU job.

## Automatic recovery schedule

GitHub Actions cron expressions use UTC. Nigeria (WAT) is UTC+1.

| Evidence | UTC schedule | Nigeria time (WAT) |
|---|---|---|
| Wan 2.1 video | 00:17, 06:17, 12:17, 18:17 | 01:17, 07:17, 13:17, 19:17 |
| Piper voice | 00:47, 06:47, 12:47, 18:47 | 01:47, 07:47, 13:47, 19:47 |
| MOSS audio generation | 03:17, 09:17, 15:17, 21:17 | 04:17, 10:17, 16:17, 22:17 |
| ComfyUI CPU server | 00:27, 06:27, 12:27, 18:27 | 01:27, 07:27, 13:27, 19:27 |
| Image pilot PNG | 00:57, 06:57, 12:57, 18:57 | 01:57, 07:57, 13:57, 19:57 |

GitHub may delay scheduled workflow starts. The jobs run on the repository's default branch. Each job checks the corresponding Kaggle kernel status first and makes at most one bounded output retrieval request when the kernel is complete. If Kaggle returns a rate-limit response, that run backs off and waits for its next scheduled window.

A manual `workflow_dispatch` starts only the Wan recovery job. Piper, MOSS, image and ComfyUI recovery are schedule-only so a manual run cannot launch several output requests at once. Do not repeatedly trigger the Wan recovery while Kaggle is rate-limiting requests.

## Find recovered files from Android

1. Open the repository's **Actions** tab.
2. Open **Recover completed Kaggle video and audio evidence**.
3. Choose the newest run whose event is **schedule**.
4. Open the relevant recovery job and confirm it completed.
5. Scroll to **Artifacts** at the bottom of the run summary and download the evidence artifact if one was produced.

Artifact names:
- `recovered-wan21-t4-video-evidence`
- `recovered-piper-voice-evidence`
- `recovered-moss-audio-generation-evidence`
- `recovered-image-pilot-png`
- `recovered-comfyui-cpu-server-evidence`

Artifacts are retained for 14 days. A run can complete successfully without an artifact when the kernel is not yet complete or Kaggle rate-limits the retrieval; inspect the job log to distinguish those cases.

## What counts as verified

**Wan video:** the workflow checks the ZIP archive, requires the report, MP4 and SHA-256 manifest, verifies the report says `video_generation_status: passed`, checks file hashes, and rejects an implausibly small MP4. This is evidence of a completed generation request, not a subjective quality review.

**Piper voice:** the workflow requires the smoke-test report and uploads any recovered WAV samples and logs. Listen to the WAV before accepting speech quality.

**MOSS:** the workflow requires a successful inference report, one valid 48 kHz WAV and matching SHA-256 checksums. A hardware rejection or setup-only report is not accepted as generated audio.

**Image pilot:** the workflow checks the PNG signature, IHDR header and plausible dimensions. Review the recovered image visually before accepting its quality.

**ComfyUI CPU server:** the workflow checks that the API started successfully and confirms no model weights were downloaded, no model was loaded and no media was generated. This is server readiness evidence only.

## Current limitations

- The repository's lightweight CI validates the recovery workflow's YAML and the Studio's tests; it does not access Kaggle's private output store.
- A scheduled run may be delayed by GitHub Actions.
- Kaggle may continue to rate-limit output retrieval. The workflow intentionally avoids rapid retries.
- No new GPU inference is started by this recovery workflow, and it does not provision a GPU.
- A recovered report or file must be inspected before the corresponding Studio feature is described as runtime-verified.
