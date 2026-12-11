# Runtime validation status

Last checked: 2026-12-11 (UTC)

This page separates repository/CI validation from real model inference. A passing unit-test workflow does not mean that a video or voice model has generated usable media.

## Verified

- GitHub Actions Python test workflow completed successfully on commit `4d7903e8c933f9c592c875032d3842684dd728b7` (run [48890764791](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48890764791)). Browser JavaScript syntax and audio launcher shell syntax passed; all **23 JSON Schema documents** passed Draft 2020-12 checks, the sample project validated, and the unit-test suite ran **578 tests successfully (3 skipped)**.
- ComfyUI dependency resolver dry-run completed successfully. It downloaded resolver wheels for measurement only; it did not install the packages or download model weights.
- Kaggle disk-capacity estimate passed for the planned Wan2.1 T2V 1.3B smoke-test set, with a reserved scratch/output allowance. This is a capacity estimate, not proof that model loading or inference succeeds.
- The Piper setup script was changed to create its isolated environment without `ensurepip`, then bootstrap it using the host pip's `--python` option. Runtime audio synthesis remains pending output retrieval.
- Schema validation is now available through `schema_validation.py` and `scripts/validate_record.py`; CI checks every `schemas/*.schema.json` contract. Four previously malformed schema files were repaired and the full 23-schema check passed.

## Awaiting runtime evidence

- **Piper voice smoke test:** the Kaggle notebook reached `KernelWorkerStatus.COMPLETE` in the earlier attempt, but the GitHub export step then received repeated HTTP 429 (`Too Many Requests`) responses from Kaggle's output-listing API. That run failed at retrieval, not at a confirmed synthesis step. A second submission with corrected report/log newline handling was submitted in [run 48889877292](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48889877292); its Kaggle submission succeeded and its filtered retrieval step remains active. No WAV output has yet been inspected, so real speech synthesis is not marked passed.
- **Wan2.1 T4 video smoke test:** the Kaggle execution was submitted and a separate filtered-output export is pending in [run 48887441953](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/48887441953). The export is configured to retrieve only the MP4, JSON report and logs—not the model weights. The export step is still active; the MP4 has not yet been retrieved or inspected, so real video generation is not marked passed.

## Safe acceptance criteria

A voice smoke test is accepted only after the report and both expected WAV files are retrieved, the WAV metadata is valid, and the same approved voice ID is confirmed for the two dialogue lines. The voice model's license remains `review_required` until separately reviewed.

A video smoke test is accepted only after the MP4 and report are retrieved, the report shows successful inference, and the MP4 can be decoded and inspected. A successful file check alone does not establish cinematic quality or character consistency.

Until those checks pass, treat the Studio as a substantial implemented production framework with CI-tested components—not yet as a proven end-to-end, one-click video generator. No paid GPU instance should be provisioned just to clear these tests.
