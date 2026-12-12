# Runtime validation status

Last checked: 2026-12-12 (WAT)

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


## Artifact inspection update — 2026-12-12

- **Latest repository CI:** [run 48903734892](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48903734892) completed successfully; all 11 checks passed. This covers repository code and workflow safeguards, not model inference.
- **Piper artifact diagnosis:** the older [Piper smoke artifact from run 48888266094](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48888266094) was downloaded and inspected. Its report confirms the failure occurred at the old ensurepip bootstrap step under Kaggle Python 3.13; no model weights were downloaded and no WAV audio was generated. The current scripts/setup_piper.sh avoids ensurepip by creating the venv with --without-pip and targeting it with the host pip --python option. That fix has passed shell syntax and repository CI checks, but has not yet been rerun on Kaggle.
- **MOSS artifact diagnosis:** the older [MOSS setup artifact from run 48696559776](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48696559776) was downloaded and inspected. Its log confirms a Kaggle Tesla T4 runtime and CUDA availability, then shows dependency resolution failing because tqdm==4.67.3 was not found on the PyTorch CUDA index. The current scripts/setup_moss.sh uses --index-strategy unsafe-best-match with PyPI and the PyTorch index to address cross-index dependency resolution. The old artifact contains the repository snapshot and failure log, not a successful setup report; no MOSS audio was generated. The current fix has passed repository CI checks but has not yet been rerun on Kaggle.
- **Scheduled recovery:** the recovery workflow is active, but no schedule-event run was present in the latest Actions run listing. Do not interpret the absence of an event as successful recovery. GitHub may delay scheduled workflows. No new GPU kernel or repeated Kaggle output request was launched during this inspection.
- **Other artifact checks:** the existing FFmpeg media pipeline artifact remains the verified assembly/export test. The older Piper and MOSS artifacts are diagnostic failure evidence, not successful runtime outputs.

## Latest validation — 2026-12-12 05:38 WAT

- **Audio package serialization:** corrected both generated JSON writers to append a real newline. Regression coverage checks the plan and timeline end with byte 0x0A and remain parseable JSON.
- **Latest full CI:** [run 48931862630](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48931862630) completed successfully on commit `719cb24fcdc70153948fd0c6a4f8c6ec269b0556`; all 14 workflow steps passed. The preceding test run [48931850239](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48931850239) failed because an intermediate version of the newline assertion expected the two literal characters `\\n`; that assertion was corrected to check `bytes([10])`. The final run is green.
- **Kaggle recovery:** no scheduled recovery event or recovered Wan/Piper/MOSS evidence artifact appeared in the latest 60 Actions runs inspected at 05:38 WAT. No new GPU notebook was launched and no manual Kaggle output retrieval was attempted. Continue to treat all three inference results as unverified until evidence is recovered and inspected.


## MOSS inference smoke preparation — 2026-12-12

- Added `notebooks/kaggle_moss_audio_smoke.ipynb`, a genuine one-clip MOSS-SoundEffect v2 inference test. It requests a five-second environmental SFX, validates the resulting 48 kHz WAV, writes a JSON report/log/SHA-256 manifest, and packages the evidence into `studio_moss_audio_smoke_bundle.zip`.
- Added the manually dispatched workflow `.github/workflows/kaggle-moss-audio-smoke.yml`. It submits the notebook once and exits; it does not poll for hours or repeat Kaggle requests. The scheduled recovery workflow now targets this audio-smoke kernel and validates the ZIP, success report, WAV metadata and checksums before publishing an artifact.
- **Hardware blocker found before spending model-download time:** the current upstream MOSS-SoundEffect v2 pipeline uses CUDA bfloat16 autocast. The earlier Kaggle setup log identified a Tesla T4, which does not support bfloat16. The new notebook checks this capability before downloading the approximately 11.2 GB checkpoint and exits early on unsupported GPUs. Package setup on T4 is not evidence that inference is compatible.
- Repository CI now syntax-compiles the notebook and checks its real-inference and evidence safeguards. The first attempt exposed a mistaken CI token check (`pipe.save_audio` instead of the notebook's `p.save_audio`); this was corrected. Latest CI run [48932935494](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48932935494) was still running unit tests when this entry was prepared.
- **No MOSS audio output is claimed.** A bfloat16-capable GPU is required to run the real inference test. No Kaggle GPU job was started during this preparation.

## Follow-up verification — 2026-12-12 05:52 WAT

- **MOSS notebook CI is now green on the latest notebook revision.** [Run 48932993727](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48932993727), commit `93ebaeb51160d11832315d7807cf520c38871427`, completed successfully. All 15 job steps passed, including GitHub Actions YAML validation, browser JavaScript syntax, dashboard API smoke, Wan notebook compilation, MOSS audio notebook compilation and safeguards, shell syntax, all JSON Schema/sample-project checks, and unit tests.
- **Kaggle recovery remains pending.** The latest 100 Actions runs contained no `schedule`-event runs. The artifact listing contained the previously known Piper/MOSS setup diagnostics, but no recovered Wan MP4, Piper WAV evidence, or MOSS generated-audio bundle. This is not evidence that the notebooks generated media.
- **No GPU job or manual Kaggle output request was started.** The existing Kaggle T4 is not suitable for the current upstream MOSS bfloat16 inference path, and Kaggle output retrieval previously returned HTTP 429. Keep the no-spend/no-long-wait approach: wait for scheduled recovery of already-completed kernels and only run MOSS inference on a confirmed bfloat16-capable GPU.
