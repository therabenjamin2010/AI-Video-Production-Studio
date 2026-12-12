# Kaggle output recovery guide

The Studio has already submitted the Wan video, Piper voice and MOSS setup notebooks to Kaggle. Their kernels reported completion, but earlier attempts to retrieve the output files were rate-limited by Kaggle. The recovery workflow retrieves existing kernel output; it does **not** launch another GPU job.

## Automatic recovery schedule

GitHub Actions cron expressions use UTC. Nigeria (WAT) is UTC+1.

| Evidence | UTC schedule | Nigeria time (WAT) |
|---|---|---|
| Wan 2.1 video | 00:17, 06:17, 12:17, 18:17 | 01:17, 07:17, 13:17, 19:17 |
| Piper voice | 00:47, 06:47, 12:47, 18:47 | 01:47, 07:47, 13:47, 19:47 |
| MOSS sound setup | 03:17, 09:17, 15:17, 21:17 | 04:17, 10:17, 16:17, 22:17 |

GitHub may delay scheduled workflow starts. The jobs run on the repository's default branch. Each job checks the corresponding Kaggle kernel status first and makes at most one bounded output retrieval request when the kernel is complete. If Kaggle returns a rate-limit response, that run backs off and waits for its next scheduled window.

A manual `workflow_dispatch` starts only the Wan recovery job. Do not repeatedly trigger it while Kaggle is rate-limiting requests.

## Find recovered files from Android

1. Open the repository's **Actions** tab.
2. Open **Recover completed Kaggle video and audio evidence**.
3. Choose the newest run whose event is **schedule**.
4. Open the relevant recovery job and confirm it completed.
5. Scroll to **Artifacts** at the bottom of the run summary and download the evidence artifact if one was produced.

Artifact names:
- `recovered-wan21-t4-video-evidence`
- `recovered-piper-voice-evidence`
- `recovered-moss-setup-evidence`

Artifacts are retained for 14 days. A run can complete successfully without an artifact when the kernel is not yet complete or Kaggle rate-limits the retrieval; inspect the job log to distinguish those cases.

## What counts as verified

**Wan video:** the workflow checks the ZIP archive, requires the report, MP4 and SHA-256 manifest, verifies the report says `video_generation_status: passed`, checks file hashes, and rejects an implausibly small MP4. This is evidence of a completed generation request, not a subjective quality review.

**Piper voice:** the workflow requires the smoke-test report and uploads any recovered WAV samples and logs. Listen to the WAV before accepting speech quality.

**MOSS:** the workflow requires the setup report. A setup report alone does not prove that a sound effect was generated; inspect its contents for package import and GPU readiness.

## Current limitations

- The repository's lightweight CI validates the recovery workflow's YAML and the Studio's tests; it does not access Kaggle's private output store.
- A scheduled run may be delayed by GitHub Actions.
- Kaggle may continue to rate-limit output retrieval. The workflow intentionally avoids rapid retries.
- No new GPU inference is started by this recovery workflow, and it does not provision a GPU.
- A recovered report or file must be inspected before the corresponding Studio feature is described as runtime-verified.
