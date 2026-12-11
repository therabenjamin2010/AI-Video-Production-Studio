# Runtime validation status

Last checked: 2026-12-12 (West Africa Time)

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

## Awaiting runtime evidence

- **Kaggle output retrieval is currently blocked by Kaggle API rate limiting.** The bounded recovery workflow [run 48895127115](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48895127115) completed its credential checks and attempted exactly one filtered output retrieval each for MOSS, Piper and Wan2.1. All three requests returned HTTP 429 (Too Many Requests) from Kaggle's `ListKernelSessionOutput` endpoint. The workflow correctly stopped without an indefinite wait; it produced no artifact. This is a retrieval/API limit, not evidence that the Kaggle kernels themselves failed. Do not immediately repeat the same endpoint requests; allow the rate limit to clear before a later bounded retry.
- **Piper voice smoke:** no WAV files or final report have been retrieved and inspected. A previous Kaggle attempt reached `KernelWorkerStatus.COMPLETE`, but output retrieval failed. Speech synthesis and voice consistency are therefore not marked passed.
- **MOSS-SoundEffect setup:** the Kaggle kernel was reported complete, but its setup report could not be retrieved because of the same Kaggle API rate limit. Package import and GPU readiness remain unverified; no sound-effect generation is marked passed.
- **Wan2.1 T4 video smoke:** the Kaggle kernel execution was submitted, but the MP4 and report have not been retrieved and decoded. Real video generation is not marked passed.
- **ACE-Step generation:** the API adapter and startup are tested, but no model weights were initialized and no music was generated.
- **Piper licensing:** the voice model license remains `review_required` until separately reviewed.

## Safe acceptance criteria

A voice smoke test is accepted only after the report and both expected WAV files are retrieved, the WAV metadata is valid, and the same approved voice ID is confirmed for the two dialogue lines. The voice model's license remains `review_required` until separately reviewed.

A video smoke test is accepted only after the MP4 and report are retrieved, the report shows successful inference, and the MP4 can be decoded and inspected. A successful file check alone does not establish cinematic quality or character consistency.

Until those checks pass, treat the Studio as a substantial implemented production framework with CI-tested components—not yet as a proven end-to-end, one-click video generator. No paid GPU instance should be provisioned just to clear these tests.
