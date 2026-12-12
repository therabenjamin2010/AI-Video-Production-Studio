# Runtime validation status

Last checked: 2026-12-12 01:09 WAT

This page separates repository/CI validation from real model inference. A passing unit-test workflow does not mean that a video or voice model has generated usable media.

## Verified

- **ACE-Step API artifact inspected:** the uploaded evidence from [run 48892259326](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48892259326) contains a valid health response and OpenAPI document with both `/release_task` and `/query_result`. The log also confirms this GitHub-hosted runner had no GPU (`torch.cuda.is_available() == False`), as expected for this startup-only check; it cannot establish GPU inference readiness or generated music quality.

- **Real FFmpeg assembly/export smoke:** completed successfully in [run 48893499816](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48893499816). The workflow generated two tiny synthetic clips plus a WAV, assembled a master MP4, rendered landscape (1920×1080 at 24 fps), portrait (1080×1920 at 30 fps), and square (1080×1080 at 30 fps) exports, then used FFprobe to verify dimensions, frame rates, duration and audio streams. The report and preview artifact were uploaded. This validates assembly/transcoding—not AI scene generation.
- **Dashboard API smoke:** passed in [run 48893221198](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48893221198). The mobile dashboard health endpoint and sample-project endpoint returned the expected structures.
- **Python tests:** [run 48895127090](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48895127090) completed successfully on commit `7b8508500ae828bc6e64bca9015ee47894628441`; the earlier [run 48893499709](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48893499709) also passed after the media-pipeline workflow was added.
- **ACE-Step API startup smoke:** passed in [run 48892259326](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48892259326). Health returned HTTP 200 and the expected task/model routes were present. Model initialization was disabled; no weights or music were generated.

- GitHub Actions Python test workflow completed successfully on commit `4d7903e8c933f9c592c875032d3842684dd728b7` (run [48890764791](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48890764791)). Browser JavaScript syntax and audio launcher shell syntax passed; all **23 JSON Schema documents** passed Draft 2020-12 checks, the sample project validated, and the unit-test suite ran **578 tests successfully (3 skipped)**.
- ComfyUI dependency resolver dry-run completed successfully. It downloaded resolver wheels for measurement only; it did not install the packages or download model weights.
- Kaggle disk-capacity estimate passed for the planned Wan2.1 T2V 1.3B smoke-test set, with a reserved scratch/output allowance. This is a capacity estimate, not proof that model loading or inference succeeds.
- The Piper setup script was changed to create its isolated environment without `ensurepip`, then bootstrap it using the host pip's `--python` option. Runtime audio synthesis remains pending output retrieval.
- Schema validation is now available through `schema_validation.py` and `scripts/validate_record.py`; CI checks every `schemas/*.schema.json` contract. Four previously malformed schema files were repaired and the full 23-schema check passed.
- ACE-Step dependency preflight completed successfully in [run 48891116825](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48891116825). The no-install resolver found 176 packages and 142 prospective downloads, including CUDA 12.8 PyTorch 2.10.0, torchvision, torchaudio and Triton. No packages or model weights were installed; no audio was generated.

## Latest repository changes verified by CI

- Added `scripts/start_remote_studio.sh` for a temporary authenticated Android browser session. It verifies local ComfyUI, starts the Studio with a random bearer token, and exposes only dashboard port 8765 through a temporary Cloudflare Quick Tunnel; ComfyUI remains loopback-only. This is a short development tunnel, not production hosting or persistent GPU provisioning.
- The Wan notebook output finalizer now packages its MP4, report and logs into one ZIP with SHA-256 checksums. A CI check compiles the actual notebook Python cell so accidental source formatting damage is caught before submission.
- The Kaggle recovery workflow checks kernel status first, makes at most one bounded output request per scheduled job, and skips evidence validation when Kaggle rate-limits retrieval.
- The Android-oriented remote launcher, recovery workflow safeguards, Kaggle notebook source checks, browser dashboard smoke test, schema validation, and Python unit tests all pass in [CI run 48902491536](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48902491536).
- The new [Kaggle output recovery guide](KAGGLE_OUTPUT_RECOVERY.md) and README link both pass the full CI suite: [guide commit run 48903417539](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48903417539) and [README update run 48903430333](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48903430333).

## Awaiting runtime evidence

- **Kaggle output retrieval is still awaiting recovery from API rate limiting.** The scheduled recovery workflow had not produced a scheduled run as of 01:09 WAT on 2026-12-12; GitHub may delay cron starts. See the [recovery guide](KAGGLE_OUTPUT_RECOVERY.md) for the schedule and artifact steps. The bounded recovery workflow [run 48895127115](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48895127115) attempted one filtered output retrieval each for MOSS, Piper and Wan2.1; all returned HTTP 429 from Kaggle's `ListKernelSessionOutput` endpoint. The recovery workflow now confirms the Wan kernel is `KernelWorkerStatus.COMPLETE`, then makes only one bounded output request every six hours. The latest deliberate recovery attempt confirmed the kernel is complete but still received HTTP 429 from `ListKernelSessionOutput`. This status does not prove that inference succeeded. The notebook now packages its MP4, report, log and SHA-256 manifest into one ZIP for future runs; the existing completed kernel predates that ZIP change, so its older individual MP4/report/log files remain eligible for recovery. No new long GPU rerun is scheduled.
- **Piper voice smoke:** no WAV files or final report have been retrieved and inspected. A previous Kaggle attempt reached `KernelWorkerStatus.COMPLETE`, but output retrieval failed. Speech synthesis and voice consistency are therefore not marked passed.
- **MOSS-SoundEffect setup:** the Kaggle kernel was reported complete, but its setup report could not be retrieved because of the same Kaggle API rate limit. Package import and GPU readiness remain unverified; no sound-effect generation is marked passed.
- **Wan2.1 T4 video smoke:** the Kaggle kernel execution was submitted, but the MP4 and report have not been retrieved and decoded. Real video generation is not marked passed.
- **ACE-Step generation:** the API adapter and startup are tested, but no model weights were initialized and no music was generated.
- **Piper licensing:** the voice model license remains `review_required` until separately reviewed.

## Safe acceptance criteria

A voice smoke test is accepted only after the report and both expected WAV files are retrieved, the WAV metadata is valid, and the same approved voice ID is confirmed for the two dialogue lines. The voice model's license remains `review_required` until separately reviewed.

A video smoke test is accepted only after the MP4 and report are retrieved, the report shows successful inference, and the MP4 can be decoded and inspected. A successful file check alone does not establish cinematic quality or character consistency.

Until those checks pass, treat the Studio as a substantial implemented production framework with CI-tested components—not yet as a proven end-to-end, one-click video generator. No paid GPU instance should be provisioned just to clear these tests.
