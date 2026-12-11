# Runtime validation status

Last checked: 2026-12-12 (West Africa Time)

This page separates repository/CI validation from real model inference. A passing unit-test workflow does not mean that a video or voice model has generated usable media.

## Verified

- **ACE-Step API artifact inspected:** the uploaded evidence from [run 48892259326](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48892259326) contains a valid health response and OpenAPI document with both `/release_task` and `/query_result`. The log also confirms this GitHub-hosted runner had no GPU (`torch.cuda.is_available() == False`), as expected for this startup-only check; it cannot establish GPU inference readiness or generated music quality.

- **Real FFmpeg assembly/export smoke:** completed successfully in [run 48893499816](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48893499816). The workflow generated two tiny synthetic clips plus a WAV, assembled a master MP4, rendered landscape (1920×1080 at 24 fps), portrait (1080×1920 at 30 fps), and square (1080×1080 at 30 fps) exports, then used FFprobe to verify dimensions, frame rates, duration and audio streams. The report and preview artifact were uploaded. This validates assembly/transcoding—not AI scene generation.
- **Dashboard API smoke:** passed in [run 48893221198](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48893221198). The mobile dashboard health endpoint and sample-project endpoint returned the expected structures.
- **Python tests:** [run 48894637126](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48894637126) completed successfully on commit `7b8508500ae828bc6e64bca9015ee47894628441`; the earlier [run 48893499709](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48893499709) also passed after the media-pipeline workflow was added.
- **ACE-Step API startup smoke:** passed in [run 48892259326](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48892259326). Health returned HTTP 200 and the expected task/model routes were present. Model initialization was disabled; no weights or music were generated.

- GitHub Actions Python test workflow completed successfully on commit `4d7903e8c933f9c592c875032d3842684dd728b7` (run [48890764791](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48890764791)). Browser JavaScript syntax and audio launcher shell syntax passed; all **23 JSON Schema documents** passed Draft 2020-12 checks, the sample project validated, and the unit-test suite ran **578 tests successfully (3 skipped)**.
- ComfyUI dependency resolver dry-run completed successfully. It downloaded resolver wheels for measurement only; it did not install the packages or download model weights.
- Kaggle disk-capacity estimate passed for the planned Wan2.1 T2V 1.3B smoke-test set, with a reserved scratch/output allowance. This is a capacity estimate, not proof that model loading or inference succeeds.
- The Piper setup script was changed to create its isolated environment without `ensurepip`, then bootstrap it using the host pip's `--python` option. Runtime audio synthesis remains pending output retrieval.
- Schema validation is now available through `schema_validation.py` and `scripts/validate_record.py`; CI checks every `schemas/*.schema.json` contract. Four previously malformed schema files were repaired and the full 23-schema check passed.
- ACE-Step dependency preflight completed successfully in [run 48891116825](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48891116825). The no-install resolver found 176 packages and 142 prospective downloads, including CUDA 12.8 PyTorch 2.10.0, torchvision, torchaudio and Triton. No packages or model weights were installed; no audio was generated.

## Awaiting runtime evidence

- **Kaggle output recovery:** [run 48892592214](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48892592214) passed credential validation and its 10-minute cooldown, but the filtered retrieval step remains `in_progress` with no artifact published at the latest check. The current retrieval command has no per-call timeout, so it may remain blocked until the workflow's 50-minute job timeout. No MOSS, Piper or Wan output has been recovered or inspected from this run.

- **Piper voice smoke test:** the Kaggle notebook reached `KernelWorkerStatus.COMPLETE` in the earlier attempt, but the GitHub export step then received repeated HTTP 429 (`Too Many Requests`) responses from Kaggle's output-listing API. That run failed at retrieval, not at a confirmed synthesis step. A second submission with corrected report/log newline handling was submitted in [run 48889877292](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48889877292); its Kaggle submission succeeded and its filtered retrieval step remains active. No WAV output has yet been inspected, so real speech synthesis is not marked passed.
- **Wan2.1 T4 video smoke test:** the Kaggle execution was submitted and a separate filtered-output export is pending in [run 48887441953](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48887441953). The export is configured to retrieve only the MP4, JSON report and logs—not the model weights. The export step has failed after the Kaggle output retrieval window/rate-limit attempts; no MP4 artifact was retrieved or inspected, so real video generation is not marked passed.
- **MOSS-SoundEffect setup:** private Kaggle GPU setup was submitted in [run 48890991056](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48890991056). It installs the isolated Python package environment and checks import/CUDA, but intentionally does not download the approximately 10 GB model weights or generate audio. The setup/report retrieval step remains active.

## Safe acceptance criteria

A voice smoke test is accepted only after the report and both expected WAV files are retrieved, the WAV metadata is valid, and the same approved voice ID is confirmed for the two dialogue lines. The voice model's license remains `review_required` until separately reviewed.

A video smoke test is accepted only after the MP4 and report are retrieved, the report shows successful inference, and the MP4 can be decoded and inspected. A successful file check alone does not establish cinematic quality or character consistency.

Until those checks pass, treat the Studio as a substantial implemented production framework with CI-tested components—not yet as a proven end-to-end, one-click video generator. No paid GPU instance should be provisioned just to clear these tests.
